"""Pull YouTube Analytics data for the channel and report what's working.

Uses the YouTube Analytics API (per-video views, watch time, retention,
subscriber pull) plus the tracker to tag each video with its slug and
format (Short vs Long-form), then ranks what's actually landing against
what isn't.

Requires the 'yt-analytics.readonly' OAuth scope in addition to 'youtube'.
If youtube_token.json predates that scope, delete it and re-run any
pipeline.upload_youtube / pipeline.schedule_youtube / pipeline.analytics_youtube
command once to re-consent in the browser.

Usage:
    .venv\\Scripts\\python.exe -m pipeline.analytics_youtube report
    .venv\\Scripts\\python.exe -m pipeline.analytics_youtube report --days 30 --limit 100
"""
import argparse
import datetime as dt
import sys

import openpyxl

from pipeline.upload_youtube import _get_credentials, _load_youtube_config, TRACKER_HEADERS

LIFETIME_START = "2015-01-01"
RECENT_GRACE_DAYS = 3  # videos younger than this haven't had time to prove anything yet
METRICS = [
    "views",
    "estimatedMinutesWatched",
    "averageViewDuration",
    "averageViewPercentage",
    "subscribersGained",
    "likes",
    "comments",
]


def _load_tracker_by_title(tracker_path):
    wb = openpyxl.load_workbook(tracker_path, data_only=True)
    ws = wb["Videos"]
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    col = {name: header.index(name) + 1 for name in TRACKER_HEADERS if name in header}
    by_title = {}
    for row in ws.iter_rows(min_row=2):
        title = row[col["Title"] - 1].value
        if not title:
            continue
        by_title[title.strip().lower()] = {
            "slug": row[col["Video"] - 1].value,
            "format": row[col["Format"] - 1].value,
        }
    return by_title


def _fetch_rows(analytics, start_date, end_date, limit):
    resp = analytics.reports().query(
        ids="channel==MINE",
        startDate=start_date,
        endDate=end_date,
        metrics=",".join(METRICS),
        dimensions="video",
        sort="-views",
        maxResults=limit,
    ).execute()
    headers = [h["name"] for h in resp.get("columnHeaders", [])]
    return headers, resp.get("rows", [])


def _fetch_video_meta(youtube, video_ids):
    meta = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        resp = youtube.videos().list(part="snippet", id=",".join(batch)).execute()
        for item in resp.get("items", []):
            meta[item["id"]] = {
                "title": item["snippet"]["title"],
                "published_at": item["snippet"]["publishedAt"],
            }
    return meta


def cmd_report(args):
    yt_config = _load_youtube_config()
    creds = _get_credentials(yt_config["client_secret_path"], yt_config["token_path"])

    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    youtube = build("youtube", "v3", credentials=creds)
    analytics = build("youtubeAnalytics", "v2", credentials=creds)

    end_date = dt.date.today().isoformat()
    start_date = LIFETIME_START if not args.days else (dt.date.today() - dt.timedelta(days=args.days)).isoformat()

    try:
        headers, rows = _fetch_rows(analytics, start_date, end_date, args.limit)
    except HttpError as exc:
        print(f"Analytics query failed: {exc}")
        print("If this is 'insufficient authentication scopes', delete youtube_token.json and "
              "re-run any pipeline.upload_youtube/schedule_youtube/analytics_youtube command to re-consent.")
        sys.exit(1)

    if not rows:
        print(f"No analytics data between {start_date} and {end_date}.")
        return

    idx = {name: i for i, name in enumerate(headers)}
    video_ids = [r[idx["video"]] for r in rows]
    meta = _fetch_video_meta(youtube, video_ids)
    tracker = _load_tracker_by_title(yt_config["tracker_path"])

    now = dt.datetime.now(dt.timezone.utc)
    records = []
    for r in rows:
        vid = r[idx["video"]]
        m = meta.get(vid, {})
        title = m.get("title", "(unknown)")
        published_at = m.get("published_at")
        age_days = None
        if published_at:
            published_dt = dt.datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            age_days = (now - published_dt).days
        match = tracker.get(title.strip().lower())
        records.append({
            "video_id": vid,
            "title": title,
            "slug": match["slug"] if match else None,
            "format": match["format"] if match else "(not in tracker)",
            "age_days": age_days,
            "views": r[idx["views"]],
            "watch_minutes": r[idx["estimatedMinutesWatched"]],
            "avg_duration_s": r[idx["averageViewDuration"]],
            "avg_pct": r[idx["averageViewPercentage"]],
            "subs_gained": r[idx["subscribersGained"]],
            "likes": r[idx["likes"]],
            "comments": r[idx["comments"]],
        })

    print(f"\nChannel performance {start_date} -> {end_date}, {len(records)} video(s) with data:\n")

    _print_table("All videos, sorted by views", records)

    mature = [r for r in records if r["age_days"] is None or r["age_days"] >= RECENT_GRACE_DAYS]
    too_new = [r for r in records if r not in mature]
    if too_new:
        print(f"\n({len(too_new)} video(s) published in the last {RECENT_GRACE_DAYS} days excluded from "
              f"the rankings below — not enough time to judge yet.)")

    shorts = [r for r in mature if r["format"] and "Short" in r["format"]]
    longform = [r for r in mature if r["format"] and "Long" in r["format"]]

    def _avg(items, key):
        vals = [x[key] for x in items if x[key] is not None]
        return sum(vals) / len(vals) if vals else 0

    if shorts or longform:
        print("\nFormat comparison (averages, matured videos only):")
        print(f"  {'':<12} {'n':>4} {'avg views':>10} {'avg-%':>7} {'avg subs':>9}")
        for label, items in (("Shorts", shorts), ("Long-form", longform)):
            if items:
                print(f"  {label:<12} {len(items):>4} {_avg(items, 'views'):>10.0f} "
                      f"{_avg(items, 'avg_pct'):>7.1f} {_avg(items, 'subs_gained'):>9.2f}")

    if mature:
        by_retention = sorted(mature, key=lambda r: r["avg_pct"], reverse=True)
        _print_table("Top 8 by retention (avg % viewed)", by_retention[:8], show_rank_metric="avg_pct")
        _print_table("Bottom 8 by retention (avg % viewed)", list(reversed(by_retention[-8:])), show_rank_metric="avg_pct")


def _print_table(heading, records, show_rank_metric=None):
    if not records:
        return
    print(f"\n{heading}:")
    print(f"  {'views':>7} {'watch-min':>9} {'avg-dur':>7} {'avg-%':>6} {'subs':>5} {'likes':>6}  label")
    for r in records:
        label = r["slug"] or r["title"][:45]
        fmt_tag = " [Short]" if r["format"] and "Short" in r["format"] else (" [Long]" if r["format"] and "Long" in r["format"] else "")
        print(f"  {r['views']:>7} {r['watch_minutes']:>9.0f} {r['avg_duration_s']:>7.1f} "
              f"{r['avg_pct']:>6.1f} {r['subs_gained']:>5} {r['likes']:>6}  {label}{fmt_tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_report = sub.add_parser("report", help="Report per-video analytics, ranked by views and retention")
    p_report.add_argument("--days", type=int, default=0, help="Lookback window in days (default: lifetime)")
    p_report.add_argument("--limit", type=int, default=100, help="Max videos to pull (default: 100)")
    p_report.set_defaults(func=cmd_report)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
