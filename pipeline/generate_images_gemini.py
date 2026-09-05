"""Generate story-scene images through the Gemini Interactions API."""

from __future__ import annotations

import base64
import binascii
import json
import os
import random
import time
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from PIL import Image, UnidentifiedImageError


GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1/models"
ASPECT_RATIO_ENUMS = {
    "1:1": "ASPECT_RATIO_ONE_BY_ONE",
    "1:4": "ASPECT_RATIO_ONE_BY_FOUR",
    "1:8": "ASPECT_RATIO_ONE_BY_EIGHT",
    "2:3": "ASPECT_RATIO_TWO_BY_THREE",
    "3:2": "ASPECT_RATIO_THREE_BY_TWO",
    "3:4": "ASPECT_RATIO_THREE_BY_FOUR",
    "4:1": "ASPECT_RATIO_FOUR_BY_ONE",
    "4:3": "ASPECT_RATIO_FOUR_BY_THREE",
    "4:5": "ASPECT_RATIO_FOUR_BY_FIVE",
    "5:4": "ASPECT_RATIO_FIVE_BY_FOUR",
    "8:1": "ASPECT_RATIO_EIGHT_BY_ONE",
    "9:16": "ASPECT_RATIO_NINE_BY_SIXTEEN",
    "16:9": "ASPECT_RATIO_SIXTEEN_BY_NINE",
    "21:9": "ASPECT_RATIO_TWENTY_ONE_BY_NINE",
}
IMAGE_SIZE_ENUMS = {
    "512": "IMAGE_SIZE_FIVE_TWELVE",
    "1K": "IMAGE_SIZE_ONE_K",
    "2K": "IMAGE_SIZE_TWO_K",
    "4K": "IMAGE_SIZE_FOUR_K",
}


class GeminiImageError(RuntimeError):
    """Raised when Gemini cannot produce a usable image."""


def _config(project: Any, section: str, key: str, default: Any) -> Any:
    return project.get_config(section, key, default)


def _settings(project: Any) -> dict[str, Any]:
    return {
        "model": str(_config(project, "gemini", "model", "gemini-3.1-flash-image")).strip(),
        "api_key_env": str(_config(project, "gemini", "api_key_env", "GEMINI_API_KEY")).strip(),
        "interval_seconds": float(_config(project, "gemini", "interval_seconds", 120)),
        "timeout_seconds": int(_config(project, "gemini", "timeout_seconds", 300)),
        "max_retries": int(_config(project, "gemini", "max_retries", 4)),
        "aspect_ratio": str(_config(project, "gemini", "aspect_ratio", "16:9")).strip(),
        "image_size": str(_config(project, "gemini", "image_size", "1K")).strip(),
        "overwrite": bool(_config(project, "images", "overwrite", False)),
    }


def _validate_settings(settings: dict[str, Any]) -> None:
    if not settings["model"]:
        raise ValueError("gemini.model must not be empty")
    if not settings["api_key_env"]:
        raise ValueError("gemini.api_key_env must not be empty")
    if settings["interval_seconds"] < 60:
        raise ValueError("gemini.interval_seconds must be at least 60 seconds")
    if settings["timeout_seconds"] <= 0:
        raise ValueError("gemini.timeout_seconds must be positive")
    if settings["aspect_ratio"] not in ASPECT_RATIO_ENUMS:
        supported = ", ".join(ASPECT_RATIO_ENUMS)
        raise ValueError(f"Unsupported Gemini aspect ratio; choose one of: {supported}")
    if settings["image_size"] not in IMAGE_SIZE_ENUMS:
        supported = ", ".join(IMAGE_SIZE_ENUMS)
        raise ValueError(f"Unsupported Gemini image size; choose one of: {supported}")
    if settings["max_retries"] < 0:
        raise ValueError("gemini.max_retries cannot be negative")


def _image_content(payload: dict[str, Any]) -> tuple[str, str]:
    candidates: list[dict[str, Any]] = []
    for candidate in payload.get("candidates", []):
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content", {})
        if not isinstance(content, dict):
            continue
        for part in content.get("parts", []):
            if not isinstance(part, dict):
                continue
            inline_data = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline_data, dict):
                data = inline_data.get("data")
                if isinstance(data, str):
                    return (
                        inline_data.get("mimeType")
                        or inline_data.get("mime_type")
                        or "image/jpeg",
                        data,
                    )
    output_image = payload.get("output_image")
    if isinstance(output_image, dict):
        candidates.append(output_image)
    if isinstance(payload.get("outputs"), list):
        candidates.extend(x for x in payload["outputs"] if isinstance(x, dict))
    if isinstance(payload.get("steps"), list):
        for step in payload["steps"]:
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            if isinstance(step.get("content"), list):
                candidates.extend(x for x in step["content"] if isinstance(x, dict))
    for item in reversed(candidates):
        if item.get("type") == "image" and isinstance(item.get("data"), str):
            return item.get("mime_type", "image/jpeg"), item["data"]
    raise GeminiImageError("Gemini returned no image output")


def _decode_image_as_png(payload: dict[str, Any]) -> bytes:
    mime_type, encoded = _image_content(payload)
    if mime_type not in {"image/jpeg", "image/png"}:
        raise GeminiImageError(
            f"Gemini returned {mime_type!r}; expected an image/jpeg or image/png response"
        )
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise GeminiImageError("Gemini returned invalid base64 image data") from exc
    try:
        with Image.open(BytesIO(image_bytes)) as source:
            source.load()
            image = source.convert("RGB")
            output = BytesIO()
            image.save(output, format="PNG")
    except (UnidentifiedImageError, OSError) as exc:
        raise GeminiImageError("Gemini returned data that is not a valid image") from exc
    png = output.getvalue()
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise GeminiImageError("Could not convert Gemini's image response to PNG")
    return png


def _retry_delay(response: requests.Response | None, interval: float, attempt: int) -> float:
    retry_after = 0.0
    if response is not None:
        try:
            retry_after = float(response.headers.get("Retry-After", 0))
        except ValueError:
            pass
    return max(interval, retry_after, min(interval * (2 ** attempt), 900)) + random.uniform(0, 5)


def _request_image(session: requests.Session, api_key: str, prompt: str, settings: dict[str, Any]) -> bytes:
    url = f"{GEMINI_API_BASE_URL}/{settings['model']}:generateContent"
    request_body = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]},
        ],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "responseFormat": {
                "image": {
                    "aspectRatio": ASPECT_RATIO_ENUMS[settings["aspect_ratio"]],
                    "imageSize": IMAGE_SIZE_ENUMS[settings["image_size"]],
                }
            },
        },
    }
    for attempt in range(settings["max_retries"] + 1):
        response: requests.Response | None = None
        try:
            response = session.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=request_body,
                timeout=settings["timeout_seconds"],
            )
            if response.status_code == 429 or response.status_code >= 500:
                raise requests.HTTPError(response=response)
            response.raise_for_status()
            return _decode_image_as_png(response.json())
        except (requests.RequestException, ValueError, GeminiImageError) as exc:
            retryable = response is None or response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt >= settings["max_retries"]:
                detail = ""
                if response is not None:
                    try:
                        detail = response.json().get("error", {}).get("message", "")
                    except ValueError:
                        detail = response.text[:300]
                raise GeminiImageError(
                    "Gemini image request failed" + (f": {detail}" if detail else "")
                ) from exc
            delay = _retry_delay(response, settings["interval_seconds"], attempt)
            if response is None:
                reason = str(exc)
            else:
                try:
                    reason = response.json().get("error", {}).get("message", "")
                except ValueError:
                    reason = response.text[:300]
                reason = f"HTTP {response.status_code}" + (f": {reason}" if reason else "")
            print(
                f"Gemini request retry {attempt + 1} after {reason}: "
                f"waiting {delay:.0f}s"
            )
            time.sleep(delay)
    raise GeminiImageError("Gemini retry loop ended unexpectedly")


def _write_atomic(path: Path, image: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(image)
    temporary.replace(path)


def generate_images_gemini(project: Any) -> None:
    """Generate missing scene images sequentially with API-aware pacing."""
    if not project.scene_plan.exists():
        raise FileNotFoundError(f"Scene plan not found: {project.scene_plan}")
    settings = _settings(project)
    _validate_settings(settings)
    api_key = os.environ.get(settings["api_key_env"], "").strip()
    if not api_key:
        raise GeminiImageError(
            f"Set the {settings['api_key_env']} environment variable before running"
        )

    with project.scene_plan.open("r", encoding="utf-8") as file:
        scenes = json.load(file).get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Scene plan must contain a non-empty 'scenes' list")

    project.images_dir.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[int, str, Path]] = []
    for scene in scenes:
        scene_id = int(scene["scene_id"])
        prompt = str(scene.get("image_prompt", "")).strip()
        if not prompt:
            raise ValueError(f"Scene {scene_id} has an empty image_prompt")
        destination = project.images_dir / f"scene_{scene_id:02d}.png"
        if destination.exists() and not settings["overwrite"]:
            continue
        pending.append((scene_id, prompt, destination))

    print("\n[5/6] Generating scene images with Gemini")
    print(f"Model   : {settings['model']}")
    print(f"Format  : {settings['aspect_ratio']} {settings['image_size']} JPEG -> PNG")
    print(f"Interval: {settings['interval_seconds']:.0f}s")
    print(f"Pending : {len(pending)}/{len(scenes)}")
    if not pending:
        print(f"Images already complete: {project.images_dir}")
        return

    session = requests.Session()
    last_request_started: float | None = None
    for index, (scene_id, prompt, destination) in enumerate(pending, start=1):
        if last_request_started is not None:
            wait = settings["interval_seconds"] - (time.monotonic() - last_request_started)
            if wait > 0:
                print(f"Rate-limit wait: {wait:.0f}s")
                time.sleep(wait)
        print(f"Scene {scene_id:02d} ({index}/{len(pending)})")
        last_request_started = time.monotonic()
        image = _request_image(session, api_key, prompt, settings)
        _write_atomic(destination, image)
        print(f"Saved: {destination.name}")
    print(f"Images saved: {project.images_dir}")
