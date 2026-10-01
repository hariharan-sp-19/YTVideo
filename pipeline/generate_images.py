"""Generate story-scene images with the Z-Image-Turbo ComfyUI API workflow."""

from __future__ import annotations

import copy
import json
import secrets
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import requests


DEFAULT_COMFY_URL = "http://127.0.0.1:8188"
DEFAULT_COMFY_OUTPUT_DIR = Path(r"D:\Projects\ComfyUI\output")
WORKFLOW_LIBRARY = Path(__file__).resolve().parent / "comfy_workflow_api"

class WorkflowError(RuntimeError):
    """Raised when the exported ComfyUI graph is missing required structure."""


class ComfyUIError(RuntimeError):
    """Raised when ComfyUI rejects or fails a generation request."""


class WorkflowGraph:
    """Resolve important workflow nodes without relying on numeric IDs."""

    def __init__(self, workflow: dict[str, dict[str, Any]]) -> None:
        self.workflow = workflow

    def nodes_of_type(self, class_type: str) -> list[tuple[str, dict[str, Any]]]:
        return [
            (node_id, node)
            for node_id, node in self.workflow.items()
            if node.get("class_type") == class_type
        ]

    def one(self, class_type: str) -> tuple[str, dict[str, Any]]:
        matches = self.nodes_of_type(class_type)
        if len(matches) != 1:
            raise WorkflowError(
                f"Expected exactly one {class_type} node; found {len(matches)}"
            )
        return matches[0]

    def connected_node(
        self,
        node: dict[str, Any],
        input_name: str,
        expected_type: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        connection = node.get("inputs", {}).get(input_name)
        if not (
            isinstance(connection, list)
            and len(connection) == 2
            and str(connection[0]) in self.workflow
        ):
            raise WorkflowError(
                f"Input {input_name!r} is not connected to a workflow node"
            )

        node_id = str(connection[0])
        upstream = self.workflow[node_id]
        if expected_type and upstream.get("class_type") != expected_type:
            raise WorkflowError(
                f"Input {input_name!r} should connect to {expected_type}, "
                f"but connects to {upstream.get('class_type')!r}"
            )
        return node_id, upstream

    def resolve(self) -> dict[str, Any]:
        """Resolve the graph, auto-detecting a Z-Image Turbo or SDXL layout.

        Z-Image Turbo workflows zero out their negative conditioning
        (``ConditioningZeroOut``); SDXL workflows feed the sampler an actual
        negative ``CLIPTextEncode`` prompt. That difference is used to tell
        the two supported layouts apart.
        """
        sampler_id, sampler = self.one("KSampler")
        positive = self.connected_node(sampler, "positive", "CLIPTextEncode")
        negative_id, negative_node = self.connected_node(sampler, "negative")
        latent_id, latent_node = self.connected_node(sampler, "latent_image")
        save = self.one("SaveImage")

        # Confirm that the save node ultimately receives this sampler's output.
        save_source_id, save_source = self.connected_node(save[1], "images")
        if save_source.get("class_type") != "VAEDecode":
            raise WorkflowError("SaveImage must receive images from VAEDecode")
        decoded_sampler_id, _ = self.connected_node(
            save_source, "samples", "KSampler"
        )
        if decoded_sampler_id != sampler_id:
            raise WorkflowError(
                "SaveImage is not connected to the selected KSampler"
            )

        negative_type = negative_node.get("class_type")
        if negative_type == "ConditioningZeroOut":
            engine = "z_image_turbo"
            if latent_node.get("class_type") != "EmptySD3LatentImage":
                raise WorkflowError(
                    "Z-Image Turbo workflow requires an EmptySD3LatentImage node"
                )
            sampling_model = self.connected_node(
                sampler, "model", "ModelSamplingAuraFlow"
            )
            diffusion_model = self.connected_node(
                sampling_model[1], "model", "UNETLoader"
            )
            model_name = diffusion_model[1].get("inputs", {}).get("unet_name")
            if model_name != "z_image_turbo_bf16.safetensors":
                raise WorkflowError(
                    "UNETLoader must use z_image_turbo_bf16.safetensors"
                )
            self.one("CLIPLoader")
            self.one("VAELoader")
        elif negative_type == "CLIPTextEncode":
            engine = "sdxl"
            if latent_node.get("class_type") != "EmptyLatentImage":
                raise WorkflowError(
                    "SDXL workflow requires an EmptyLatentImage node"
                )
            checkpoints = self.nodes_of_type("CheckpointLoaderSimple")
            if not checkpoints:
                raise WorkflowError(
                    "SDXL workflow requires a CheckpointLoaderSimple node"
                )
            model_name = checkpoints[0][1].get("inputs", {}).get("ckpt_name")
        else:
            raise WorkflowError(
                f"Unsupported negative-conditioning node type: {negative_type!r}"
            )

        return {
            "engine": engine,
            "model_name": model_name or "unknown",
            "sampler": (sampler_id, sampler),
            "positive": positive,
            "latent": (latent_id, latent_node),
            "save": save,
            "decode": (save_source_id, save_source),
        }


def _config(project: Any, section: str, key: str, default: Any) -> Any:
    return project.get_config(section, key, default)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def _workflow_path(project: Any) -> Path:
    configured = _config(project, "images", "workflow", None)
    if not configured:
        raise ValueError("Missing config value: images.workflow")
    if not isinstance(configured, str) or not configured.strip():
        raise ValueError("images.workflow must be a non-empty file name or path")
    path = Path(configured.strip())
    if not path.is_absolute():
        path = WORKFLOW_LIBRARY / path
    return path.resolve()


# Fallback values used only when the project config doesn't set them,
# tuned per detected workflow graph (Z-Image Turbo vs. SDXL sample well
# differently, so one set of defaults doesn't fit both).
GRAPH_DEFAULTS: dict[str, dict[str, Any]] = {
    "z_image_turbo": {
        "width": 1344,
        "height": 768,
        "steps": 8,
        "cfg": 1.0,
        "sampler": "res_multistep",
        "scheduler": "simple",
    },
    "sdxl": {
        "width": 1216,
        "height": 704,
        "steps": 30,
        "cfg": 6.0,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
    },
}


def _runtime_settings(project: Any, graph_engine: str) -> dict[str, Any]:
    """Build all runtime settings, using defaults that fit the detected graph."""
    output_dir = Path(
        _config(project, "comfyui", "output_dir", str(DEFAULT_COMFY_OUTPUT_DIR))
    ).expanduser()
    if not output_dir.is_absolute():
        output_dir = project.root / output_dir

    defaults = GRAPH_DEFAULTS[graph_engine]

    return {
        "comfy_url": str(
            _config(project, "comfyui", "url", DEFAULT_COMFY_URL)
        ).rstrip("/"),
        "output_dir": output_dir.resolve(),
        "trigger_word": str(
            _config(project, "visual_style", "trigger_word", "")
        ).strip(),
        "width": int(_config(project, "images", "width", defaults["width"])),
        "height": int(_config(project, "images", "height", defaults["height"])),
        "steps": int(_config(project, "images", "steps", defaults["steps"])),
        "cfg": float(_config(project, "images", "cfg", defaults["cfg"])),
        "sampler_name": _config(project, "images", "sampler", defaults["sampler"]),
        "scheduler": _config(project, "images", "scheduler", defaults["scheduler"]),
        "denoise": float(_config(project, "images", "denoise", 1.0)),
        "timeout_seconds": int(
            _config(project, "images", "generation_timeout_seconds", 600)
        ),
        "poll_seconds": float(_config(project, "images", "poll_seconds", 1.0)),
        "retries": int(_config(project, "images", "retries", 1)),
        "overwrite": bool(_config(project, "images", "overwrite", True)),
    }


def _build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"Accept": "application/json"})
    return session


def check_comfyui(session: requests.Session, comfy_url: str) -> None:
    try:
        response = session.get(f"{comfy_url}/system_stats", timeout=10)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ComfyUIError(
            f"ComfyUI is unavailable at {comfy_url}. Start ComfyUI and retry."
        ) from exc


def generate_images(project: Any) -> None:
    """Generate one image for every scene in ``project.scene_plan``."""
    engine = str(_config(project, "images", "engine", "comfyui")).strip().lower()
    if engine != "comfyui":
        raise ValueError(
            f"Unsupported images.engine {engine!r}; expected 'comfyui'"
        )

    if not project.scene_plan.exists():
        raise FileNotFoundError(f"Scene plan not found: {project.scene_plan}")

    print("\n[5/6] Generating scene images")

    workflow_path = _workflow_path(project)
    base_workflow = _load_json(workflow_path)
    nodes = WorkflowGraph(base_workflow).resolve()
    graph_engine = nodes["engine"]
    scene_data = _load_json(project.scene_plan)
    scenes = scene_data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene plan must contain a non-empty 'scenes' list")

    project.images_dir.mkdir(parents=True, exist_ok=True)

    settings = _runtime_settings(project, graph_engine)
    _validate_settings(settings)

    session = _build_session()
    check_comfyui(session, settings["comfy_url"])

    print(f"Scenes : {len(scenes)}")
    print(f"Workflow: {workflow_path.name}")
    print(f"ComfyUI: {settings['comfy_url']}")
    print(f"Size   : {settings['width']}x{settings['height']}")
    print(f"Engine : {graph_engine}")
    print(f"Model  : {nodes['model_name']}")

    for scene in scenes:
        destination = project.images_dir / f"scene_{int(scene['scene_id']):02d}.png"
        if destination.exists() and not settings["overwrite"]:
            print(f"Skipping existing: {destination.name}")
            continue

        last_error: Exception | None = None
        for attempt in range(settings["retries"] + 1):
            try:
                generate_scene(
                    project=project,
                    session=session,
                    base_workflow=base_workflow,
                    nodes=nodes,
                    scene=scene,
                    settings=settings,
                )
                last_error = None
                break
            except (requests.RequestException, ComfyUIError) as exc:
                last_error = exc
                if attempt >= settings["retries"]:
                    break
                wait = 2 ** attempt
                print(f"Retrying scene after error: {exc} (wait {wait}s)")
                time.sleep(wait)
        if last_error:
            raise last_error

    print(f"Images saved: {project.images_dir}")


def _validate_settings(settings: dict[str, Any]) -> None:
    if settings["width"] <= 0 or settings["height"] <= 0:
        raise ValueError("Image width and height must be positive")
    if settings["width"] % 8 or settings["height"] % 8:
        raise ValueError("Image width and height must be divisible by 8")
    if settings["steps"] <= 0:
        raise ValueError("Sampling steps must be positive")
    if not 0 <= settings["denoise"] <= 1:
        raise ValueError("Denoise must be between 0 and 1")
    if settings["timeout_seconds"] <= 0 or settings["poll_seconds"] <= 0:
        raise ValueError("Timeout and poll interval must be positive")
    if settings["retries"] < 0:
        raise ValueError("Retries cannot be negative")


def generate_scene(
    project: Any,
    session: requests.Session,
    base_workflow: dict[str, Any],
    nodes: dict[str, tuple[str, dict[str, Any]]],
    scene: dict[str, Any],
    settings: dict[str, Any],
) -> None:
    try:
        scene_id = int(scene["scene_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid scene_id in scene: {scene!r}") from exc

    image_prompt = str(scene.get("image_prompt", "")).strip()
    if not image_prompt:
        raise ValueError(f"Scene {scene_id} has an empty image_prompt")

    trigger = settings["trigger_word"]
    if trigger and trigger.casefold() not in image_prompt.casefold():
        image_prompt = f"{trigger}, {image_prompt}"

    workflow = copy.deepcopy(base_workflow)

    positive_id = nodes["positive"][0]
    sampler_id = nodes["sampler"][0]
    latent_id = nodes["latent"][0]
    save_id = nodes["save"][0]

    workflow[positive_id]["inputs"]["text"] = image_prompt

    sampler_inputs = workflow[sampler_id]["inputs"]
    sampler_inputs.update(
        {
            "seed": secrets.randbelow(1_000_000_000_000_000) + 1,
            "steps": settings["steps"],
            "cfg": settings["cfg"],
            "sampler_name": settings["sampler_name"],
            "scheduler": settings["scheduler"],
            "denoise": settings["denoise"],
        }
    )

    workflow[latent_id]["inputs"].update(
        {
            "width": settings["width"],
            "height": settings["height"],
            "batch_size": 1,
        }
    )

    prefix = f"{project.name}_scene_{scene_id:02d}"
    workflow[save_id]["inputs"]["filename_prefix"] = prefix

    start = scene.get("start", "?")
    end = scene.get("end", "?")
    print(f"\nScene {scene_id:02d} ({start} -> {end})")

    prompt_id = queue_prompt(session, settings["comfy_url"], workflow)
    result = wait_for_completion(
        session=session,
        comfy_url=settings["comfy_url"],
        prompt_id=prompt_id,
        timeout_seconds=settings["timeout_seconds"],
        poll_seconds=settings["poll_seconds"],
    )

    images = result.get("outputs", {}).get(save_id, {}).get("images", [])
    if not images:
        raise ComfyUIError(
            f"Scene {scene_id}: SaveImage node produced no image"
        )

    image_info = images[0]
    filename = image_info.get("filename")
    if not filename:
        raise ComfyUIError(
            f"Scene {scene_id}: ComfyUI returned image metadata without a filename"
        )

    source = _safe_output_path(
        settings["output_dir"],
        str(image_info.get("subfolder", "")),
        str(filename),
    )
    destination = project.images_dir / f"scene_{scene_id:02d}.png"

    if not source.is_file():
        raise FileNotFoundError(f"ComfyUI output missing: {source}")

    temporary = destination.with_suffix(".png.part")
    try:
        shutil.copy2(source, temporary)
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()

    print(f"Saved: {destination.name}")


def _safe_output_path(root: Path, subfolder: str, filename: str) -> Path:
    root_resolved = root.resolve()
    candidate = (root / subfolder / filename).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ComfyUIError(
            f"ComfyUI returned an unsafe output path: {candidate}"
        ) from exc
    return candidate


def queue_prompt(
    session: requests.Session,
    comfy_url: str,
    workflow: dict[str, Any],
) -> str:
    try:
        response = session.post(
            f"{comfy_url}/prompt",
            json={"prompt": workflow, "client_id": str(uuid.uuid4())},
            timeout=30,
        )
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = _response_detail(exc.response)
        raise ComfyUIError(f"ComfyUI rejected the workflow: {detail}") from exc
    except requests.RequestException as exc:
        raise ComfyUIError(f"Failed to queue ComfyUI prompt: {exc}") from exc

    payload = response.json()
    prompt_id = payload.get("prompt_id")
    if not prompt_id:
        raise ComfyUIError(f"ComfyUI returned no prompt_id: {payload}")
    return str(prompt_id)


def wait_for_completion(
    session: requests.Session,
    comfy_url: str,
    prompt_id: str,
    timeout_seconds: int,
    poll_seconds: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds

    while time.monotonic() < deadline:
        try:
            response = session.get(
                f"{comfy_url}/history/{prompt_id}",
                timeout=30,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ComfyUIError(f"Failed while polling ComfyUI: {exc}") from exc

        history = response.json()
        if prompt_id in history:
            result = history[prompt_id]
            status = result.get("status", {})
            if status.get("status_str") == "error" or not status.get(
                "completed", True
            ):
                messages = status.get("messages", [])
                raise ComfyUIError(
                    "ComfyUI generation failed: "
                    + json.dumps(messages, ensure_ascii=False)
                )
            return result

        time.sleep(poll_seconds)

    raise ComfyUIError(
        f"Timed out after {timeout_seconds}s waiting for prompt {prompt_id}"
    )


def _response_detail(response: requests.Response | None) -> str:
    if response is None:
        return "no response"
    try:
        payload = response.json()
        return json.dumps(payload, ensure_ascii=False)
    except ValueError:
        return response.text[:2000] or f"HTTP {response.status_code}"
