import json


def create_scene_plan(project):
    if not project.timestamps.exists():
        raise FileNotFoundError(
            f"Timestamps not found: {project.timestamps}"
        )

    project.scenes_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    print("\n[3/6] Creating scene plan")

    with open(
        project.timestamps,
        "r",
        encoding="utf-8",
    ) as f:
        timing_data = json.load(f)

    scenes = []

    for index, segment in enumerate(
        timing_data["segments"],
        start=1,
    ):
        narration = segment["text"].strip()

        start = round(segment["start"], 3)
        end = round(segment["end"], 3)

        scenes.append({
            "scene_id": index,
            "start": start,
            "end": end,
            "duration": round(end - start, 3),
            "narration": narration,

            # Filled later by the visual-prompt LLM.
            "image_prompt": ""
        })

    output = {
        "project": project.name,
        "scene_count": len(scenes),
        "scenes": scenes
    }

    with open(
        project.scene_plan,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            output,
            f,
            indent=2,
            ensure_ascii=False,
        )

    print(f"Created {len(scenes)} scenes")
    print(f"Scene plan saved: {project.scene_plan}")

    return project.scene_plan