"""Add or update a project's row in video_tracker_updated.xlsx.

Format and Duration are always derived from the actual rendered video via
ffprobe, never typed by hand, so they can't drift from reality. Title,
Description, and Hashtags are creative content someone (an agent or a human)
has to write; pass them in directly or via --metadata-json.

Usage:
    .venv\\Scripts\\python.exe -m pipeline.update_tracker <slug> --metadata-json path.json
    .venv\\Scripts\\python.exe -m pipeline.update_tracker <slug> --title "..." --description "..." --hashtags "a, b, c"

metadata.json shape:
    {"title": "...", "description": "...", "hashtags": "a, b, c"}

If a row for <slug> already exists, its Title/Description/Hashtags/Format/
Duration are updated in place and its Uploaded value is left untouched
(pass --uploaded / --not-uploaded to override it explicitly). If no row
exists, a new one is appended, styled to match the existing rows, with
Uploaded defaulting to FALSE.
"""
import argparse
import copy
import json
import subprocess
import sys
from pathlib import Path

import openpyxl
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from pipeline.project import APPLICATION_ROOT, GLOBAL_CONFIG_FILE

TRACKER_HEADERS = ["Video", "Format", "Duration", "Title", "Description", "Hashtags", "Uploaded"]
GREEN_FILL = "FFC6EFCE"


def _tracker_path():
    with open(GLOBAL_CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)
    return APPLICATION_ROOT / config.get("youtube", {}).get("tracker_path", "video_tracker_updated.xlsx")


def _final_video_path(slug):
    candidates = [
        APPLICATION_ROOT / "projects" / slug / "final" / f"{slug}.mp4",
        APPLICATION_ROOT / "projects" / "Uploaded" / slug / "final" / f"{slug}.mp4",
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"No final video found for '{slug}' in projects/{slug}/final/ or "
        f"projects/Uploaded/{slug}/final/"
    )


def probe_format_and_duration(video_path):
    """Return (format_label, 'M:SS') by inspecting the actual rendered video."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-show_entries", "format=duration",
            "-of", "json",
            str(video_path),
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(result.stdout)
    width = data["streams"][0]["width"]
    height = data["streams"][0]["height"]
    duration = float(data["format"]["duration"])

    is_vertical = height > width
    format_label = "Short (9:16)" if is_vertical else "Long-form (16:9)"

    total_seconds = round(duration)
    minutes, seconds = divmod(total_seconds, 60)
    duration_label = f"{minutes}:{seconds:02d}"

    return format_label, duration_label


def _header_columns(ws):
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    return {name: header.index(name) + 1 for name in TRACKER_HEADERS if name in header}


def _find_row(ws, col, slug):
    for row in ws.iter_rows(min_row=2):
        if row[col["Video"] - 1].value == slug:
            return row[0].row
    return None


def update_tracker(slug, title, description, hashtags, uploaded=None, tracker_path=None):
    tracker_path = tracker_path or _tracker_path()
    if not tracker_path.is_file():
        raise FileNotFoundError(f"Tracker not found: {tracker_path}")

    video_path = _final_video_path(slug)
    format_label, duration_label = probe_format_and_duration(video_path)

    wb = openpyxl.load_workbook(tracker_path, data_only=False)
    ws = wb["Videos"]
    col = _header_columns(ws)

    row_num = _find_row(ws, col, slug)
    is_new = row_num is None

    if is_new:
        row_num = ws.max_row + 1
        template_row = 2
        values = {
            "Video": slug, "Format": format_label, "Duration": duration_label,
            "Title": title, "Description": description, "Hashtags": hashtags,
            "Uploaded": bool(uploaded) if uploaded is not None else False,
        }
        for name, value in values.items():
            src = ws.cell(row=template_row, column=col[name])
            dst = ws.cell(row=row_num, column=col[name])
            dst.value = value
            dst.font = copy.copy(src.font)
            dst.fill = copy.copy(src.fill)
            dst.border = copy.copy(src.border)
            dst.alignment = copy.copy(src.alignment)
            dst.number_format = src.number_format
        ws.row_dimensions[row_num].height = ws.row_dimensions[template_row].height

        dv = DataValidation(type="list", formula1='"TRUE,FALSE"', allow_blank=False)
        dv.add(f"G{row_num}:G{row_num}")
        ws.add_data_validation(dv)
        rule = CellIsRule(operator="equal", formula=["TRUE"],
                           fill=PatternFill(start_color=GREEN_FILL, end_color=GREEN_FILL, fill_type="solid"))
        ws.conditional_formatting.add(f"G{row_num}:G{row_num}", rule)
    else:
        ws.cell(row=row_num, column=col["Format"]).value = format_label
        ws.cell(row=row_num, column=col["Duration"]).value = duration_label
        ws.cell(row=row_num, column=col["Title"]).value = title
        ws.cell(row=row_num, column=col["Description"]).value = description
        ws.cell(row=row_num, column=col["Hashtags"]).value = hashtags
        if uploaded is not None:
            ws.cell(row=row_num, column=col["Uploaded"]).value = bool(uploaded)

    wb.save(tracker_path)
    return {
        "row": row_num, "new": is_new, "format": format_label,
        "duration": duration_label, "tracker_path": str(tracker_path),
    }


def main():
    parser = argparse.ArgumentParser(description="Add or update a project's row in video_tracker_updated.xlsx.")
    parser.add_argument("slug", help="Project slug (folder name under projects/)")
    parser.add_argument("--metadata-json", help="Path to a JSON file with title/description/hashtags")
    parser.add_argument("--title")
    parser.add_argument("--description")
    parser.add_argument("--hashtags", help="Comma-separated hashtag list, no # symbols")
    parser.add_argument("--uploaded", action="store_true", default=None, help="Mark this row Uploaded = TRUE")
    parser.add_argument("--not-uploaded", dest="uploaded", action="store_false", help="Mark this row Uploaded = FALSE")
    args = parser.parse_args()

    if args.metadata_json:
        meta = json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))
        title = meta["title"]
        description = meta["description"]
        hashtags = meta["hashtags"]
    else:
        if not (args.title and args.description and args.hashtags):
            parser.error("Provide --metadata-json, or all of --title/--description/--hashtags")
        title, description, hashtags = args.title, args.description, args.hashtags

    try:
        result = update_tracker(args.slug, title, description, hashtags, uploaded=args.uploaded)
    except FileNotFoundError as exc:
        print(f"Error: {exc}")
        sys.exit(1)

    action = "Added new" if result["new"] else "Updated"
    print(f"{action} row {result['row']} for '{args.slug}' in {result['tracker_path']}")
    print(f"  format   : {result['format']}")
    print(f"  duration : {result['duration']}")


if __name__ == "__main__":
    main()
