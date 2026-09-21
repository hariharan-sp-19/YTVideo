import json
import math
import subprocess
from pathlib import Path

from pipeline.generate_captions import generate_captions


OUTPUT_FPS = 30


def render_video(project):
    if not project.scene_plan.exists():
        raise FileNotFoundError(
            f"Scene plan not found: {project.scene_plan}"
        )

    if not project.narration.exists():
        raise FileNotFoundError(
            f"Narration missing: {project.narration}"
        )

    print("\n[6/6] Rendering final video")

    with open(
        project.scene_plan,
        "r",
        encoding="utf-8",
    ) as f:
        scene_data = json.load(f)

    scenes = scene_data["scenes"]

    if not scenes:
        raise RuntimeError(
            "Scene plan contains no scenes"
        )

    concat_file = (
        project.final_dir
        / "images.txt"
    )

    audio_duration = get_audio_duration(project)
    timeline = build_timeline(scenes, audio_duration)

    # Give the concat demuxer the same time base as the output video.  Without
    # this it treats still images as 25 fps and rounds every scene duration;
    # the error accumulates and makes later images drift away from narration.
    lines = ["ffconcat version 1.0"]

    for item in timeline:
        image = (
            project.images_dir
            / f"scene_{item['scene_id']:02d}.png"
        )

        if not image.exists():
            raise FileNotFoundError(
                f"Missing image: {image}"
            )

        safe_path = str(image).replace(
            "\\",
            "/"
        )

        lines.append(
            f"file '{safe_path}'"
        )

        lines.append(
            f"option framerate {OUTPUT_FPS}"
        )

        lines.append(
            f"duration {item['frame_duration'] / OUTPUT_FPS:.9f}"
        )

    # concat demuxer requires final image repeated
    final_image = (
        project.images_dir
        / f"scene_{timeline[-1]['scene_id']:02d}.png"
    )

    lines.append(
        f"file '{str(final_image).replace(chr(92), '/')}'"
    )
    lines.append(
        f"option framerate {OUTPUT_FPS}"
    )

    concat_file.write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    print("\nTimeline:")

    for item in timeline:
        print(
            f"Scene {item['scene_id']:02d}: "
            f"{item['start']:.3f} -> "
            f"{item['end']:.3f}"
        )

    first_image = (
        project.images_dir
        / f"scene_{timeline[0]['scene_id']:02d}.png"
    )
    width, height = get_image_dimensions(first_image)
    is_vertical = height > width

    captions_path = None
    if is_vertical:
        captions_path = generate_captions(project, width, height)
        if captions_path is not None:
            print(f"\nCaptions: {captions_path}")

    command = [
        "ffmpeg",
        "-y",

        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),

        "-i", str(project.narration),
    ]

    music_path = _resolve_music_path(project)

    if music_path is not None:
        volume_db = float(project.get_config("music", "volume_db", -22))
        command += ["-stream_loop", "-1", "-i", str(music_path)]

        video_filter = f"[0:v]fps={OUTPUT_FPS},format=yuv420p"
        if captions_path is not None:
            video_filter += f",ass={_escape_ffmpeg_path(captions_path)}"
        video_filter += "[vout]"

        audio_filter = (
            f"[2:a]volume={volume_db}dB[music];"
            "[1:a][music]amix=inputs=2:duration=first:"
            "dropout_transition=2:normalize=0[aout]"
        )

        command += [
            "-filter_complex", video_filter + ";" + audio_filter,
            "-map", "[vout]",
            "-map", "[aout]",
        ]
        print(f"\nMusic: {music_path} ({volume_db} dB)")
    else:
        video_filter = f"fps={OUTPUT_FPS},format=yuv420p"
        if captions_path is not None:
            video_filter += f",ass={_escape_ffmpeg_path(captions_path)}"
        command += ["-vf", video_filter]

    command += [
        "-c:v",
        "libx264",

        "-preset",
        "medium",

        "-crf",
        "18",

        "-c:a",
        "aac",

        "-b:a",
        "192k",

        "-t",
        f"{audio_duration:.6f}",

        str(project.final_video),
    ]

    subprocess.run(
        command,
        check=True
    )

    print(
        f"\nFinal video: "
        f"{project.final_video}"
    )

    return project.final_video


def _resolve_music_path(project):
    if not bool(project.get_config("music", "enabled", False)):
        return None
    track = project.get_config("music", "track", "")
    if not track:
        return None
    path = Path(track)
    if not path.is_absolute():
        path = project.root / path
    if not path.is_file():
        raise FileNotFoundError(f"Configured music track not found: {path}")
    return path


def build_timeline(
    scenes,
    audio_duration,
):
    if not math.isfinite(audio_duration) or audio_duration <= 0:
        raise ValueError("Audio duration must be a positive finite number")

    timeline = []
    previous_start = -1.0

    for index, scene in enumerate(scenes):
        scene_start = float(scene["start"])
        if not math.isfinite(scene_start) or scene_start < 0:
            raise ValueError(
                f"Scene {scene.get('scene_id', index + 1)} has an invalid start"
            )
        if scene_start < previous_start:
            raise ValueError("Scene start times must be in ascending order")
        previous_start = scene_start

        if index == 0:
            start = 0.0
        else:
            start = scene_start

        if index < len(scenes) - 1:
            end = float(scenes[index + 1]["start"])
        else:
            end = audio_duration

        if end <= start or end > audio_duration:
            raise ValueError(
                f"Scene {scene.get('scene_id', index + 1)} has invalid timing "
                f"({start:.3f} -> {end:.3f})"
            )

        start_frame = round(start * OUTPUT_FPS)
        end_frame = (
            round(end * OUTPUT_FPS)
            if index < len(scenes) - 1
            else math.ceil(audio_duration * OUTPUT_FPS)
        )

        timeline.append({
            "scene_id": scene["scene_id"],
            "start": start,
            "end": end,
            "duration": max(
                0.01,
                end - start
            ),
            # Quantize absolute cut points, rather than independently rounding
            # durations.  This prevents frame-rounding error from accumulating.
            "frame_duration": max(1, end_frame - start_frame),
        })

    return timeline


def get_image_dimensions(image_path):
    command = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=p=0",
        str(image_path),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
    )

    width, height = result.stdout.strip().split(",")
    return int(width), int(height)


def _escape_ffmpeg_path(path):
    # ffmpeg filter arguments treat ':' and '\' specially, so on Windows a
    # path like "D:\a\b.ass" must become "D\:/a/b.ass" for the ass filter.
    posix_path = str(path).replace("\\", "/")
    escaped = posix_path.replace(":", "\\:")
    return f"'{escaped}'"


def get_audio_duration(project):
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(project.narration),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
    )

    return float(
        result.stdout.strip()
    )
