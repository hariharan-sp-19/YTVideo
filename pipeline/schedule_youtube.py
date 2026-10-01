"""Batch-upload videos as private, then schedule them to go public on a cadence.

This is the mechanical half of a "drip release" workflow: N videos uploaded
at once, each set to turn public automatically at its own time via YouTube's
`publishAt` field, spaced across the day. No process needs to be running at
each release time — YouTube handles that server-side.

Two-step flow, matching a "generate overnight, approve in the morning" cadence:

1. upload-batch — uploads each slug as PRIVATE (no publish time set yet) and
   writes a manifest to schedules/<date>.json. Nothing is scheduled to go
   public at this point.

2. approve — reads that manifest and sets each video's publishAt to a slot
   on a fixed cadence, capped at a maximum number of releases per day
   (default: 4/day, every 180 minutes starting 11:00, in the given timezone).
   Once a day fills up, the remaining videos roll onto the next day(s) —
   a 24-video manifest is spread across multiple days rather than dumped
   into one, so the videos don't cannibalize each other's reach. Only after
   this step will anything become public, and only at its scheduled time.
   Run with --dry-run first to preview the schedule.

Usage:
    .venv\\Scripts\\python.exe -m pipeline.schedule_youtube upload-batch --slugs a,b,c [--date YYYY-MM-DD]
    .venv\\Scripts\\python.exe -m pipeline.schedule_youtube status --date YYYY-MM-DD
    .venv\\Scripts\\python.exe -m pipeline.schedule_youtube approve --date YYYY-MM-DD --dry-run
    .venv\\Scripts\\python.exe -m pipeline.schedule_youtube approve --date YYYY-MM-DD
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline.project import APPLICATION_ROOT
from pipeline.upload_youtube import (
    _get_credentials,
    _load_youtube_config,
    _mark_uploaded,
    _read_tracker_row,
    upload_one,
)

SCHEDULES_DIR = APPLICATION_ROOT / "schedules"
DEFAULT_TIMEZONE = "America/Los_Angeles"
DEFAULT_START = "11:00"
DEFAULT_INTERVAL_MINUTES = 180
DEFAULT_PER_DAY = 4
PER_DAY_WARNING = 6


def _manifest_path(date_str):
    return SCHEDULES_DIR / f"{date_str}.json"


def _load_manifest(date_str):
    path = _manifest_path(date_str)
    if not path.is_file():
        raise FileNotFoundError(f"No manifest for {date_str}: {path}")
    return json.loads(path.read_text(encoding="utf-8")), path


def _save_manifest(date_str, manifest):
    SCHEDULES_DIR.mkdir(parents=True, exist_ok=True)
    _manifest_path(date_str).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def cmd_upload_batch(args):
    yt_config = _load_youtube_config()
    tracker_path = yt_config["tracker_path"]
    slugs = [s.strip() for s in args.slugs.split(",") if s.strip()]
    if not slugs:
        print("No slugs given.")
        sys.exit(1)

    date_str = _resolve_target_date(args.date)

    entries = []
    for slug in slugs:
        _, ws, col, row_num = _read_tracker_row(tracker_path, slug)
        title = ws.cell(row=row_num, column=col["Title"]).value if row_num else slug

        result = upload_one(slug, "private", yt_config["category_id"], tracker_path, dry_run=args.dry_run)
        if not result:
            print(f"[abort] '{slug}' failed to upload; stopping batch. Already-uploaded videos in this "
                  f"batch are still live as private on YouTube — this only stops adding more to the manifest.")
            sys.exit(1)

        if not args.dry_run:
            entries.append({"slug": slug, "title": title, "video_id": result})

    if args.dry_run:
        print(f"\n[dry-run] would upload {len(slugs)} video(s) and write a manifest for {date_str}.")
        return

    manifest = {"date": date_str, "status": "uploaded", "entries": entries}
    _save_manifest(date_str, manifest)
    print(f"\nUploaded {len(entries)} video(s), all PRIVATE. Manifest written: {_manifest_path(date_str)}")
    print(f"Nothing is scheduled to go public yet — run 'approve --date {date_str}' when ready.")


def _resolve_target_date(explicit_date):
    if explicit_date:
        return explicit_date
    return dt.date.today().isoformat()


def cmd_status(args):
    date_str = _resolve_target_date(args.date)
    try:
        manifest, path = _load_manifest(date_str)
    except FileNotFoundError as exc:
        print(exc)
        sys.exit(1)

    print(f"Manifest: {path}")
    print(f"Status  : {manifest.get('status', 'unknown')}")
    print(f"Videos  : {len(manifest.get('entries', []))}\n")
    for i, entry in enumerate(manifest.get("entries", []), start=1):
        when = entry.get("publish_at", "(not yet scheduled)")
        print(f"  {i:2d}. {entry['slug']:<35} {entry['title'][:50]:<50} {when}")


def cmd_approve(args):
    date_str = _resolve_target_date(args.date)
    try:
        manifest, path = _load_manifest(date_str)
    except FileNotFoundError as exc:
        print(exc)
        sys.exit(1)

    entries = manifest.get("entries", [])
    if not entries:
        print("Manifest has no entries.")
        sys.exit(1)
    if manifest.get("status") == "scheduled":
        print(f"Manifest for {date_str} is already scheduled. Nothing to do.")
        return
    if args.per_day > PER_DAY_WARNING:
        print(f"Warning: {args.per_day}/day is high — releasing that many Shorts in one day tends to "
              f"cannibalize each video's own reach. Consider {PER_DAY_WARNING} or fewer.")

    tz = ZoneInfo(args.timezone)
    start_h, start_m = (int(x) for x in args.start.split(":"))
    start_date = dt.date.fromisoformat(date_str)

    slots = []
    for i in range(len(entries)):
        day_offset, slot_in_day = divmod(i, args.per_day)
        day = start_date + dt.timedelta(days=day_offset)
        slots.append(
            dt.datetime.combine(day, dt.time(start_h, start_m), tzinfo=tz)
            + dt.timedelta(minutes=args.interval_minutes * slot_in_day)
        )

    days_needed = -(-len(entries) // args.per_day)  # ceil division
    print(f"{'[dry-run] ' if args.dry_run else ''}Schedule for {date_str} ({args.timezone}): "
          f"{len(entries)} videos, {args.per_day}/day, spread across {days_needed} day(s)\n")
    for entry, slot in zip(entries, slots):
        print(f"  {slot.strftime('%Y-%m-%d %H:%M %Z'):<28} {entry['slug']:<35} {entry['title'][:50]}")

    if args.dry_run:
        print("\nDry run only — nothing scheduled. Re-run without --dry-run to confirm and go live.")
        return

    yt_config = _load_youtube_config()
    creds = _get_credentials(yt_config["client_secret_path"], yt_config["token_path"])
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    youtube = build("youtube", "v3", credentials=creds)

    failures = 0
    for entry, slot in zip(entries, slots):
        video_id = entry.get("video_id")
        if not video_id:
            print(f"  [skip] {entry['slug']}: no video_id in manifest")
            failures += 1
            continue
        if entry.get("publish_at"):
            print(f"  [skip] {entry['slug']}: already scheduled -> {entry['publish_at']}")
            continue
        publish_at = slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            youtube.videos().update(
                part="status",
                body={
                    "id": video_id,
                    "status": {"privacyStatus": "private", "publishAt": publish_at, "selfDeclaredMadeForKids": False},
                },
            ).execute()
            entry["publish_at"] = publish_at
            print(f"  scheduled: {entry['slug']} -> {publish_at}")
        except HttpError as exc:
            print(f"  [error] {entry['slug']}: {exc}")
            failures += 1

    manifest["status"] = "uploaded" if failures else "scheduled"
    _save_manifest(date_str, manifest)
    if failures:
        print(f"\n{failures} of {len(entries)} video(s) failed to schedule — manifest left as 'uploaded' so "
              f"you can fix the issue and re-run 'approve' (already-scheduled entries will be skipped).")
    print(f"Manifest updated: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_upload = sub.add_parser("upload-batch", help="Upload a batch of videos as private and write a manifest")
    p_upload.add_argument("--slugs", required=True, help="Comma-separated project slugs")
    p_upload.add_argument("--date", help="Target release date YYYY-MM-DD (default: today)")
    p_upload.add_argument("--dry-run", action="store_true")
    p_upload.set_defaults(func=cmd_upload_batch)

    p_status = sub.add_parser("status", help="Show a manifest's contents")
    p_status.add_argument("--date", help="Manifest date YYYY-MM-DD (default: today)")
    p_status.set_defaults(func=cmd_status)

    p_approve = sub.add_parser("approve", help="Schedule a manifest's videos to go public on a cadence")
    p_approve.add_argument("--date", help="Manifest date YYYY-MM-DD (default: today)")
    p_approve.add_argument("--start", default=DEFAULT_START, help="First release time each day, HH:MM (default: 11:00)")
    p_approve.add_argument("--interval-minutes", type=int, default=DEFAULT_INTERVAL_MINUTES, help="Minutes between releases on the same day (default: 180)")
    p_approve.add_argument("--per-day", type=int, default=DEFAULT_PER_DAY, help="Max videos to release per day; extras roll onto later days (default: 4)")
    p_approve.add_argument("--timezone", default=DEFAULT_TIMEZONE, help="IANA timezone (default: America/Los_Angeles)")
    p_approve.add_argument("--dry-run", action="store_true")
    p_approve.set_defaults(func=cmd_approve)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
