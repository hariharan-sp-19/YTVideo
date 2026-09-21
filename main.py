import argparse
import sys

from pipeline.project import StoryProject
from pipeline.generate_audio import generate_audio
from pipeline.align_audio import align_audio
from pipeline.create_scene_plan import create_scene_plan
from pipeline.generate_images import generate_images
from pipeline.render_video import render_video


STAGES = {
    "audio": generate_audio,
    "align": align_audio,
    "scene-plan": create_scene_plan,
    "images": generate_images,
    "render": render_video,
}
DEFAULT_STAGES = list(STAGES)


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Run the StoryVideo pipeline for a project. Story narration and "
            "scene image prompts are written directly into story.txt and "
            "scenes/scene_plan.json (by hand, or by an agent skill) before "
            "the 'images' and 'render' stages run."
        )
    )
    parser.add_argument("project_folder", help=r"Example: projects\alcatraz")
    parser.add_argument(
        "--stages",
        help=(
            "Comma-separated stages to run, in order: "
            + ",".join(DEFAULT_STAGES)
            + ". Defaults to all stages."
        ),
    )
    parser.add_argument(
        "--from-stage",
        dest="from_stage",
        choices=DEFAULT_STAGES,
        help="Run this stage and every stage after it (mutually exclusive with --stages).",
    )
    return parser.parse_args()


def resolve_stage_names(args):
    if args.stages and args.from_stage:
        print("Use either --stages or --from-stage, not both.")
        sys.exit(1)

    if args.stages:
        names = [name.strip() for name in args.stages.split(",") if name.strip()]
    elif args.from_stage:
        start = DEFAULT_STAGES.index(args.from_stage)
        names = DEFAULT_STAGES[start:]
    else:
        names = DEFAULT_STAGES

    unknown = [name for name in names if name not in STAGES]
    if unknown:
        print(f"Unknown stage(s): {', '.join(unknown)}")
        print(f"Valid stages: {', '.join(DEFAULT_STAGES)}")
        sys.exit(1)

    return names


def main():
    args = parse_args()
    stage_names = resolve_stage_names(args)

    project = StoryProject(args.project_folder)
    project.validate()
    project.create_output_directories()

    print("\n================================")
    print("STORYVIDEO")
    print("================================")
    print(f"Project : {project.name}")
    print(f"Story   : {project.story}")
    print(f"Stages  : {', '.join(stage_names)}")

    try:
        for name in stage_names:
            STAGES[name](project)
    except Exception as exc:
        print("\n================================")
        print("PIPELINE FAILED")
        print("================================")
        print(exc)
        raise

    print("\n================================")
    print("STORYVIDEO COMPLETE")
    print("================================")
    print(project.final_video)


if __name__ == "__main__":
    main()
