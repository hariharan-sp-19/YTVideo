import sys

from pipeline.project import StoryProject
from pipeline.generate_audio import generate_audio
from pipeline.align_audio import align_audio
from pipeline.create_scene_plan import create_scene_plan
from pipeline.generate_image_prompts import generate_image_prompts
from pipeline.generate_images import generate_images
from pipeline.render_video import render_video


def main():
    if len(sys.argv) != 2:
        print(
            "\nUsage:\n"
            "python main.py <project_folder>\n\n"
            "Example:\n"
            "python main.py projects\\alcatraz"
        )
        sys.exit(1)

    project = StoryProject(
        sys.argv[1]
    )

    project.validate()
    project.create_output_directories()

    print("\n================================")
        print("YTVIDEO")
    print("================================")
    print(f"Project : {project.name}")
    print(f"Story   : {project.story}")

    try:
        # generate_audio(project)

        # align_audio(project)

        # create_scene_plan(project)

        # generate_image_prompts(project)

        # generate_images(project)

        render_video(project)

    except Exception as exc:
        print("\n================================")
        print("PIPELINE FAILED")
        print("================================")
        print(exc)

        raise

    print("\n================================")
    print("YTVIDEO COMPLETE")
    print("================================")
    print(project.final_video)


if __name__ == "__main__":
    main()
