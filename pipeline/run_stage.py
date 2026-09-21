"""Run one local StoryVideo pipeline stage from the command line."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from pipeline.project import StoryProject


def _stage_runner(stage: str) -> Callable[[StoryProject], object]:
    if stage == "audio":
        from pipeline.generate_audio import generate_audio

        return generate_audio
    if stage == "align":
        from pipeline.align_audio import align_audio

        return align_audio
    if stage == "scene-plan":
        from pipeline.create_scene_plan import create_scene_plan

        return create_scene_plan
    if stage == "images":
        from pipeline.generate_images import generate_images

        return generate_images
    if stage == "render":
        from pipeline.render_video import render_video

        return render_video
    raise ValueError(f"Unsupported stage: {stage}")


def run_stage(project_path: str | Path, stage: str) -> object:
    """Load a project and run exactly one local stage."""
    project = StoryProject(project_path)
    project.validate()
    project.create_output_directories()
    return _stage_runner(stage)(project)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run one local StoryVideo pipeline stage."
    )
    parser.add_argument("project", help="Project directory, such as projects\\alcatraz")
    parser.add_argument(
        "stage",
        choices=("audio", "align", "scene-plan", "images", "render"),
    )
    args = parser.parse_args()
    run_stage(args.project, args.stage)


if __name__ == "__main__":
    main()