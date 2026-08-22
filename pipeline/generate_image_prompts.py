from pathlib import Path
import json
from copy import deepcopy

import requests


OLLAMA_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "gemma4:12b"
DEFAULT_TIMEOUT = 600


MASTER_PROMPTS_DIR = Path(__file__).resolve().parent / "masterPrompts"


def resolve_master_prompt_path(project):
    """Resolve the configured prompt name against the prompt library."""
    configured = project.get_config(
        "image_prompt_generation", "master_prompt", None
    )
    if not isinstance(configured, str) or not configured.strip():
        raise ValueError(
            "Missing config value: image_prompt_generation.master_prompt"
        )

    path = Path(configured.strip())
    if not path.is_absolute():
        path = MASTER_PROMPTS_DIR / path
    return path.resolve()


def load_master_prompt(project):
    """Load the prompt-generation system prompt selected by project config."""
    path = resolve_master_prompt_path(project)

    if not path.is_file():
        raise FileNotFoundError(f"Master prompt file not found: {path}")
    prompt = path.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError(f"Master prompt file is empty: {path}")
    return prompt, path


def get_generation_settings(project):
    """Collect prompt-generation settings from the project config."""
    return {
        "model": project.get_config(
            "image_prompt_generation", "model", DEFAULT_MODEL
        ),
        "ollama_url": project.get_config(
            "image_prompt_generation", "ollama_url", OLLAMA_URL
        ),
        "timeout": project.get_config(
            "image_prompt_generation", "timeout", DEFAULT_TIMEOUT
        ),
        "temperature": project.get_config(
            "image_prompt_generation", "temperature", 0.3
        ),
        "think": project.get_config(
            "image_prompt_generation", "think", True
        ),
        "num_predict": int(project.get_config(
            "image_prompt_generation", "num_predict", 1024
        )),
        "num_ctx": int(project.get_config(
            "image_prompt_generation", "num_ctx", 8192
        )),
    }


def generate_image_prompts(project):
    """Generate and write one SDXL prompt for every scene in the project."""

    if not project.scene_plan.exists():
        raise FileNotFoundError(
            f"Scene plan not found: {project.scene_plan}"
        )

    if not project.story.exists():
        raise FileNotFoundError(
            f"Story not found: {project.story}"
        )

    master_prompt, master_prompt_path = load_master_prompt(project)

    settings = get_generation_settings(project)

    print("\n[4/6] Generating image prompts")
    print(f"LLM    : {settings['model']}")
    print(f"Prompt : {master_prompt_path.name}")

    story = project.story.read_text(
        encoding="utf-8"
    ).strip()

    if not story:
        raise RuntimeError(
            f"Story is empty: {project.story}"
        )

    with open(
        project.scene_plan,
        "r",
        encoding="utf-8",
    ) as file:
        scene_plan = json.load(file)

    scenes = scene_plan.get("scenes")

    if not isinstance(scenes, list) or not scenes:
        raise RuntimeError(
            "Scene plan must contain a non-empty 'scenes' array."
        )

    validate_scene_plan(scenes)

    visual_style = project.config.get(
        "visual_style",
        {},
    )

    updated_scene_plan = deepcopy(scene_plan)
    total = len(scenes)

    for index, scene in enumerate(updated_scene_plan["scenes"], start=1):
        scene_id = scene["scene_id"]
        print(f"Scene prompt {index}/{total} (scene {scene_id})")
        generated = request_scene_prompt(
            master_prompt=master_prompt,
            story=story,
            visual_style=visual_style,
            scene=scene,
            settings=settings,
        )
        scene["image_prompt"] = generated
        write_scene_plan(project.scene_plan, updated_scene_plan)

    print(f"Image prompts written: {project.scene_plan}")
    return project.scene_plan


def request_scene_prompt(master_prompt, story, visual_style, scene, settings):
    """Generate and validate the prompt for exactly one scene."""
    scene_for_llm = {
        "scene_id": scene["scene_id"],
        "narration": scene["narration"],
        "duration": scene.get("duration"),
    }
    response = requests.post(
        settings["ollama_url"],
        json={
            "model": settings["model"],
            "stream": False,
            "think": settings["think"],
            "format": build_response_schema(scene_count=1),
            "messages": [
                {
                    "role": "system",
                    "content": master_prompt,
                },
                {
                    "role": "user",
                    "content": build_user_prompt(
                        story=story,
                        visual_style=visual_style,
                        scenes=[scene_for_llm],
                    ),
                },
            ],
            "options": {
                "temperature": settings["temperature"],
                "num_predict": settings["num_predict"],
                "num_ctx": settings["num_ctx"],
            },
        },
        timeout=settings["timeout"],
    )

    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        raise RuntimeError(
            "Ollama request failed with status "
            f"{response.status_code}:\n{response.text}"
        ) from exc

    try:
        result = response.json()
        message = result["message"]
        content = message["content"]
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(
            "Ollama returned an unexpected response:\n"
            f"{response.text}"
        ) from exc

    if not isinstance(content, str) or not content.strip():
        metadata = {
            "model": result.get("model"),
            "done": result.get("done"),
            "done_reason": result.get("done_reason"),
            "prompt_eval_count": result.get("prompt_eval_count"),
            "eval_count": result.get("eval_count"),
            "thinking_length": len(str(message.get("thinking", ""))),
        }
        raise RuntimeError(
            "Ollama returned an empty response for structured output. "
            "Completion metadata:\n"
            + json.dumps(metadata, indent=2, ensure_ascii=False)
        )

    try:
        llm_output = json.loads(content.strip())
    except json.JSONDecodeError as exc:
        metadata = {
            "done": result.get("done"),
            "done_reason": result.get("done_reason"),
            "prompt_eval_count": result.get("prompt_eval_count"),
            "eval_count": result.get("eval_count"),
            "configured_num_predict": settings["num_predict"],
            "configured_num_ctx": settings["num_ctx"],
            "response_characters": len(content),
        }
        preview = content[:1000]
        if len(content) > len(preview):
            preview += "\n... [partial response truncated in error message]"
        raise RuntimeError(
            "Ollama returned incomplete or invalid JSON. "
            "Completion metadata:\n"
            + json.dumps(metadata, indent=2, ensure_ascii=False)
            + f"\nResponse preview:\n{preview}"
        ) from exc

    generated = validate_llm_output(
        llm_output=llm_output,
        expected_scenes=[scene],
    )
    return generated[scene["scene_id"]]


def write_scene_plan(path, scene_plan):
    """Persist completed prompts atomically after each successful scene."""
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(scene_plan, file, indent=2, ensure_ascii=False)
    temporary.replace(path)


def build_response_schema(scene_count):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "scenes": {
                "type": "array",
                "minItems": scene_count,
                "maxItems": scene_count,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "scene_id": {
                            "type": "integer",
                        },
                        "image_prompt": {
                            "type": "string",
                            "minLength": 1,
                        },
                    },
                    "required": [
                        "scene_id",
                        "image_prompt",
                    ],
                },
            },
        },
        "required": ["scenes"],
    }


def build_user_prompt(story, visual_style, scenes):
    return f"""
FULL STORY

{story}

PROJECT VISUAL CONFIGURATION

{json.dumps(visual_style, indent=2, ensure_ascii=False)}

SCENES

{json.dumps(scenes, indent=2, ensure_ascii=False)}

Create exactly one image_prompt for every supplied scene.

Use the full story only to understand historical context, recurring characters,
locations, and continuity. The visible content of each prompt must directly
represent that scene's narration.

Return the scenes in their original order and preserve every scene_id.
""".strip()


def validate_scene_plan(scenes):
    scene_ids = set()

    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise RuntimeError(
                f"Scene at index {index} is not an object."
            )

        scene_id = scene.get("scene_id")
        narration = scene.get("narration")

        if not isinstance(scene_id, int):
            raise RuntimeError(
                f"Scene at index {index} has an invalid scene_id."
            )

        if scene_id in scene_ids:
            raise RuntimeError(
                f"Duplicate scene_id in scene plan: {scene_id}"
            )

        if not isinstance(narration, str) or not narration.strip():
            raise RuntimeError(
                f"Scene {scene_id} has empty narration."
            )

        scene_ids.add(scene_id)


def validate_llm_output(llm_output, expected_scenes):
    if not isinstance(llm_output, dict):
        raise RuntimeError(
            "LLM output must be a JSON object."
        )

    returned_scenes = llm_output.get("scenes")

    if not isinstance(returned_scenes, list):
        raise RuntimeError(
            "LLM output does not contain a valid 'scenes' array."
        )

    expected_ids = [
        scene["scene_id"]
        for scene in expected_scenes
    ]

    generated = {}

    for item in returned_scenes:
        if not isinstance(item, dict):
            raise RuntimeError(
                "LLM returned an invalid scene object."
            )

        scene_id = item.get("scene_id")
        image_prompt = item.get("image_prompt")

        if not isinstance(scene_id, int):
            raise RuntimeError(
                "LLM returned a non-integer scene_id."
            )

        if scene_id in generated:
            raise RuntimeError(
                f"LLM returned duplicate scene_id: {scene_id}"
            )

        if not isinstance(image_prompt, str):
            raise RuntimeError(
                f"Scene {scene_id} has an invalid image_prompt."
            )

        image_prompt = image_prompt.strip()

        if not image_prompt:
            raise RuntimeError(
                f"Scene {scene_id} has an empty image_prompt."
            )

        generated[scene_id] = image_prompt

    returned_ids = set(generated)
    expected_id_set = set(expected_ids)

    missing_ids = expected_id_set - returned_ids
    unexpected_ids = returned_ids - expected_id_set

    if missing_ids:
        raise RuntimeError(
            "LLM did not return prompts for scenes: "
            f"{sorted(missing_ids)}"
        )

    if unexpected_ids:
        raise RuntimeError(
            "LLM returned unexpected scene IDs: "
            f"{sorted(unexpected_ids)}"
        )

    returned_order = [
        item["scene_id"]
        for item in returned_scenes
    ]

    if returned_order != expected_ids:
        raise RuntimeError(
            "LLM returned scenes in the wrong order. "
            f"Expected {expected_ids}, received {returned_order}."
        )

    return generated
