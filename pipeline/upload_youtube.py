"""Upload finished project videos to YouTube, tracked via video_tracker_updated.xlsx.

One-time setup (you must do this yourself in your own Google account):

1. Go to https://console.cloud.google.com/ and create (or pick) a project.
2. APIs & Services -> Library -> enable "YouTube Data API v3".
3. APIs & Services -> OAuth consent screen -> configure it (External is fine;
   add your own Google account as a test user if the app stays in "Testing").
4. APIs & Services -> Credentials -> Create Credentials -> OAuth client ID ->
   Application type "Desktop app". Download the JSON.
5. Save that file as youtube_client_secret.json in the repository root (next
   to config.json). It is gitignored and never uploaded anywhere.

The first time you run this script it opens a browser window for you to sign
in and approve access; after that it reuses a cached token
(youtube_token.json, also gitignored) and won't ask again until it expires.

Usage:
    .venv\\Scripts\\python.exe -m pipeline.upload_youtube <slug> [--privacy private|unlisted|public]
    .venv\\Scripts\\python.exe -m pipeline.upload_youtube --all [--privacy ...]
    .venv\\Scripts\\python.exe -m pipeline.upload_youtube <slug> --dry-run

Every upload defaults to --privacy private. Nothing goes public unless you
explicitly pass --privacy public (or unlisted).
"""
import argparse
import json
import sys
from pathlib import Path

import openpyxl

from pipeline.project import APPLICATION_ROOT, GLOBAL_CONFIG_FILE

# youtube.upload alone can insert videos but 403s on videos.update (needed to set
# publishAt for scheduled release) and can't read the Analytics API, so request
# the broader youtube scope plus read-only analytics.
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
TRACKER_HEADERS = ["Video", "Format", "Duration", "Title", "Description", "Hashtags", "Uploaded"]


def _load_youtube_config():
    with open(GLOBAL_CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)
    yt = config.get("youtube", {})
    return {
        "client_secret_path": APPLICATION_ROOT / yt.get("client_secret_path", "youtube_client_secret.json"),
        "token_path": APPLICATION_ROOT / yt.get("token_path", "youtube_token.json"),
        "default_privacy": yt.get("default_privacy", "private"),
        "category_id": str(yt.get("category_id", "27")),
        "tracker_path": APPLICATION_ROOT / yt.get("tracker_path", "video_tracker_updated.xlsx"),
    }


def _get_credentials(client_secret_path, token_path):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secret_path.exists():
                raise FileNotFoundError(
                    f"Missing {client_secret_path.name}. See the setup steps in this file's "
                    f"module docstring (pipeline/upload_youtube.py) to create it."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return creds


def _read_tracker_row(tracker_path, slug):
    wb = openpyxl.load_workbook(tracker_path, data_only=False)
    ws = wb["Videos"]
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    col = {name: header.index(name) + 1 for name in TRACKER_HEADERS if name in header}

    for row in ws.iter_rows(min_row=2):
        if row[col["Video"] - 1].value == slug:
            return wb, ws, col, row[0].row
    return wb, ws, col, None


def _all_pending_rows(tracker_path):
    wb = openpyxl.load_workbook(tracker_path, data_only=False)
    ws = wb["Videos"]
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    col = {name: header.index(name) + 1 for name in TRACKER_HEADERS if name in header}

    slugs = []
    for row in ws.iter_rows(min_row=2):
        slug = row[col["Video"] - 1].value
        uploaded = row[col["Uploaded"] - 1].value
        if slug and uploaded is not True:
            slugs.append(slug)
    return slugs


def _mark_uploaded(tracker_path, wb, ws, col, row_num):
    ws.cell(row=row_num, column=col["Uploaded"]).value = True
    wb.save(tracker_path)


def _final_video_path(slug):
    candidates = [
        APPLICATION_ROOT / "projects" / slug / "final" / f"{slug}.mp4",
        APPLICATION_ROOT / "projects" / "Uploaded" / slug / "final" / f"{slug}.mp4",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


def upload_one(slug, privacy, category_id, tracker_path, dry_run=False):
    """Upload one project's video. Returns the new video ID on success, True on
    a successful dry-run (no ID exists yet), or None on failure/skip."""
    video_path = _final_video_path(slug)
    if not video_path.is_file():
        print(f"[skip] {slug}: no final video at {video_path}")
        return None

    wb, ws, col, row_num = _read_tracker_row(tracker_path, slug)
    if row_num is None:
        print(f"[skip] {slug}: no row in {tracker_path.name}")
        return None

    title = ws.cell(row=row_num, column=col["Title"]).value or slug
    description = ws.cell(row=row_num, column=col["Description"]).value or ""
    hashtags_raw = ws.cell(row=row_num, column=col["Hashtags"]).value or ""
    tags = [t.strip() for t in hashtags_raw.split(",") if t.strip()]

    print(f"\n{'[dry-run] ' if dry_run else ''}{slug}")
    print(f"  file        : {video_path}")
    print(f"  title       : {title}")
    print(f"  privacy     : {privacy}")
    print(f"  category    : {category_id}")
    print(f"  tags ({len(tags)}) : {', '.join(tags[:6])}{' ...' if len(tags) > 6 else ''}")

    if dry_run:
        return True

    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError

    yt_config = _load_youtube_config()
    creds = _get_credentials(yt_config["client_secret_path"], yt_config["token_path"])
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"  uploading... {int(status.progress() * 100)}%")
        except HttpError as exc:
            print(f"  [error] {exc}")
            return None

    video_id = response["id"]
    print(f"  uploaded    : https://youtu.be/{video_id}")

    _mark_uploaded(tracker_path, wb, ws, col, row_num)
    print(f"  tracker     : marked Uploaded = TRUE in {tracker_path.name}")
    return video_id


def main():
    parser = argparse.ArgumentParser(description="Upload finished StoryVideo projects to YouTube.")
    parser.add_argument("slug", nargs="?", help="Project slug (folder name under projects/), e.g. alphazero-alien-chess")
    parser.add_argument("--all", action="store_true", help="Upload every tracker row not yet marked Uploaded")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], help="Overrides config.json youtube.default_privacy (private if unset)")
    parser.add_argument("--category", help="YouTube category ID override, e.g. 28 for Science & Technology")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be uploaded without calling the API")
    args = parser.parse_args()

    if not args.slug and not args.all:
        parser.error("Provide a project slug, or pass --all")

    yt_config = _load_youtube_config()
    privacy = args.privacy or yt_config["default_privacy"]
    category_id = args.category or yt_config["category_id"]
    tracker_path = yt_config["tracker_path"]
    if not tracker_path.is_file():
        print(f"Tracker not found: {tracker_path}")
        sys.exit(1)

    slugs = _all_pending_rows(tracker_path) if args.all else [args.slug]
    if not slugs:
        print("Nothing pending to upload.")
        return

    ok = 0
    for slug in slugs:
        if upload_one(slug, privacy, category_id, tracker_path, dry_run=args.dry_run):
            ok += 1
    print(f"\n{ok}/{len(slugs)} succeeded.")


if __name__ == "__main__":
    main()
