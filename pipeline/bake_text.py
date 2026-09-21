"""Composite a short bold highlight phrase onto each scene image.

This is an opt-in extra step for the stick-figure "baked text" style. It does
not touch ``generate_images`` or ``render_video`` and is never called by the
default pipeline stages — run it by hand, after images are generated, only
for projects using this style:

    from pipeline.project import StoryProject
    from pipeline.bake_text import bake_highlight_text
    bake_highlight_text(StoryProject(r"projects\\my-project"))

Each scene's ``highlight_text`` field (a short 1-3 word phrase, written by
hand alongside its ``image_prompt``) is drawn in bold caps near the bottom of
that scene's image. The original AI-generated image is preserved under
``images_raw/`` before compositing, so re-running this is always safe and the
clean artwork is never lost.
"""
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_PATH = Path(r"C:\Windows\Fonts\impact.ttf")
FILL_COLOR = (255, 255, 255, 255)
STROKE_COLOR = (0, 0, 0, 255)
VERTICAL_POSITION = 0.80  # fraction of image height, text vertical center
MAX_WIDTH_FRACTION = 0.86
START_SIZE_FRACTION = 0.11
MIN_FONT_SIZE = 24


def bake_highlight_text(project):
    if not project.scene_plan.exists():
        raise FileNotFoundError(f"Scene plan not found: {project.scene_plan}")

    scene_data = json.loads(project.scene_plan.read_text(encoding="utf-8"))
    scenes = scene_data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise RuntimeError("Scene plan must contain a non-empty 'scenes' list")

    if not FONT_PATH.is_file():
        raise FileNotFoundError(f"Font not found: {FONT_PATH}")

    raw_dir = project.images_dir.parent / "images_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    print("\nBaking highlight text into scene images")

    baked = 0
    for scene in scenes:
        scene_id = int(scene["scene_id"])
        text = str(scene.get("highlight_text", "")).strip()

        if not text:
            print(f"Scene {scene_id:02d}: no highlight_text, skipping")
            continue

        image_path = project.images_dir / f"scene_{scene_id:02d}.png"
        if not image_path.exists():
            raise FileNotFoundError(f"Missing image: {image_path}")

        raw_path = raw_dir / f"scene_{scene_id:02d}.png"
        if not raw_path.exists():
            shutil.copy2(image_path, raw_path)

        _bake_text_onto_image(raw_path, image_path, text)
        print(f"Scene {scene_id:02d}: baked '{text}'")
        baked += 1

    print(f"Baked {baked} scene(s). Images: {project.images_dir}")
    print(f"Untouched originals: {raw_dir}")


def _bake_text_onto_image(source_path, destination_path, text):
    image = Image.open(source_path).convert("RGBA")
    width, height = image.size

    display_text = text.upper()
    draw = ImageDraw.Draw(image)

    font_size = _fit_font_size(
        draw,
        display_text,
        max_width=int(width * MAX_WIDTH_FRACTION),
        start_size=int(height * START_SIZE_FRACTION),
    )
    font = ImageFont.truetype(str(FONT_PATH), font_size)
    stroke_width = max(2, font_size // 18)

    bbox = draw.textbbox((0, 0), display_text, font=font, stroke_width=stroke_width)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    x = (width - text_width) / 2 - bbox[0]
    y = height * VERTICAL_POSITION - text_height / 2 - bbox[1]

    draw.text(
        (x, y),
        display_text,
        font=font,
        fill=FILL_COLOR,
        stroke_width=stroke_width,
        stroke_fill=STROKE_COLOR,
    )

    image.convert("RGB").save(destination_path)


def _fit_font_size(draw, text, max_width, start_size):
    size = max(start_size, MIN_FONT_SIZE)
    while size > MIN_FONT_SIZE:
        font = ImageFont.truetype(str(FONT_PATH), size)
        stroke_width = max(2, size // 18)
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        if bbox[2] - bbox[0] <= max_width:
            return size
        size -= 4
    return MIN_FONT_SIZE
