---
name: storyvideo-from-title
description: "Create or resume StoryVideo projects in two formats: 16:9 cinematic 2D-comic videos whose images are supplied through the Google Flow extension, or local vertical stick-man shorts generated with Z-Image Turbo."
---

# StoryVideo from Title

Create or resume a StoryVideo in this repository. Use the current Codex model for story and image-prompt writing. Preserve completed artifacts unless regeneration is explicitly requested.

## Choose the workflow

Accept these modes:

1. `comic-prompts` (alias: `prompts`) — From a title, create narration, audio, alignment, scene plan, and 16:9 cinematic 2D-comic prompts. Stop so the user can generate images with the Google Flow extension.
2. `comic-finish` (alias: `finish`) — Validate an existing comic project and its extension-generated images, then render the final 16:9 video locally.
3. `stickman` — From a funny title or premise, create a complete vertical stick-man short, generate its images locally with Z-Image Turbo, and render it. The finished video must not exceed one minute.
4. `facts-comic` (alias: `shorts`, `facts`) — From a "did you know"-style fact title, create a complete vertical short in a modern comic-illustration painting style, generate its images locally with Z-Image Turbo, and render it. The finished video must not exceed one minute.

If the user does not specify a mode, ask whether they want `comic-prompts`, `comic-finish`, `stickman`, or `facts-comic`. Require a title for `comic-prompts`, `stickman`, and `facts-comic`. For `comic-finish`, accept the project slug or original title and resolve the existing project.

These are separate workflows. Never use 9:16 for the comic workflow, and never use 16:9 for the stick-man or facts-comic workflows.

## Shared project workflow

- Create a concise filesystem-safe slug under `projects/<slug>`.
- Resume existing non-empty checkpoints instead of overwriting them.
- Write narration only to `story.txt`; keep sources or working notes in a separate file.
- Run missing local preparation stages in order:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> audio
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> align
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> scene-plan
```

The checkpoints are `audio/narration.wav`, `timestamps/timestamps.json`, and `scenes/scene_plan.json`.

Fill only blank `image_prompt` fields and preserve every other scene field and scene order. Write valid UTF-8 JSON atomically and verify every scene has a non-empty prompt.

## Comic workflow: Google Flow extension, 16:9

### `comic-prompts`

1. Read `pipeline/masterPrompts/storyscript.txt` and write a factual, engaging narration. Research factual claims when needed and keep citations out of narration.
2. Aim for a natural 3–4 minute video. The preferred ceiling is 3,000 words and the absolute ceiling is 3,500 words.
3. Run audio, alignment, and scene planning.
4. Read `pipeline/masterPrompts/sketch.txt` and write cinematic 2D comic-book prompts for every scene.
5. Every image prompt must specify `borderless 16:9`, preserve character and period continuity, and contain no visible text or captions.
6. Stop before image generation. Tell the user to load `scenes/scene_plan.json` in `extension/flow-image-batch-extension`, select 16:9 in Google Flow, and save results as `images/scene_<id padded to two digits>.png`.

Do not call Gemini, Higgsfield, or local ComfyUI in `comic-prompts`.

### `comic-finish`

1. Require a completed scene plan and one non-empty image for every scene.
2. Verify that each image is 16:9. Report missing or incorrectly shaped images instead of silently stretching them.
3. Run the local renderer:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> render
```

4. Verify `projects/<slug>/final/<slug>.mp4` exists and is non-empty.

## Stick-man workflow: local Z-Image Turbo, 9:16

Use this for funny office stories, knock-knock jokes, and other short visual comedy.

1. Write a compact narration designed to finish in at most 60 seconds. Prefer about 90–130 words; never proceed if the generated narration audio exceeds 60 seconds. Shorten and regenerate it when necessary.
2. Run audio, alignment, and scene planning.
3. Write direct Z-Image-Turbo-friendly prompts with one visual joke or action per scene. Maintain the same stick-man designs and accent colors throughout.
4. Every prompt must specify minimalist stick-man illustration, bold black lines, simple expressive faces, uncluttered backgrounds, no readable text, and vertical 9:16 composition. The comic prompt template's prohibition on stick figures does not apply in this mode.
5. Generate images only through local ComfyUI using `pipeline/comfy_workflow_api/image_z_image_turbo.json`, `z_image_turbo_bf16.safetensors`, 768×1344 output, 8 steps, CFG 1.0, `res_multistep`, and the `simple` scheduler.
6. Use `images/scene_<id padded to two digits>.png` as resumable checkpoints and skip existing non-empty images.
7. Confirm all expected images are valid non-empty 768×1344 PNGs, then render locally.
8. Verify the final MP4 exists, is non-empty, is 9:16, and does not exceed 60 seconds.

Do not use the Google Flow extension, Gemini, or Higgsfield in `stickman` mode.

## Facts-comic workflow: local Z-Image Turbo, 9:16

Use this for "did you know"-style fact and trivia shorts (science, history, nature, space, and similar topics).

1. Write a compact, hook-first narration designed to finish in at most 60 seconds. Open with "Did you know..." or an equally strong hook, then 2-4 escalating facts and a punchy closer. Prefer about 90-160 words; never proceed if the generated narration audio exceeds 60 seconds. Shorten and regenerate it when necessary.
2. Run audio, alignment, and scene planning.
3. Write each scene's `image_prompt` by following `pipeline/masterPrompts/facts_comic_9x16.txt`. Depict the concrete real-world moment or object each narration sentence describes rather than diagrams, charts, or symbolic imagery. Reuse the same figure design and clothing for any recurring human subject across scenes.
4. Every prompt must begin with "Vertical 9:16 modern comic-illustration digital painting, [shot type]..." and end with the fixed style suffix from the master prompt file. Never name a style to avoid (e.g. "anime", "Ghibli", "watercolor") anywhere in the prompt text itself — this workflow's negative conditioning is disabled at generation time, so naming a style at all can bias the image toward it.
5. Generate images only through local ComfyUI using `pipeline/comfy_workflow_api/image_z_image_turbo.json`, `z_image_turbo_bf16.safetensors`, 768x1344 output, 8 steps, CFG 1.0, `res_multistep`, and the `simple` scheduler.
6. Use `images/scene_<id padded to two digits>.png` as resumable checkpoints and skip existing non-empty images.
7. Confirm all expected images are valid non-empty 768x1344 PNGs, then render locally.
8. Verify the final MP4 exists, is non-empty, is 9:16, and does not exceed 60 seconds.

Do not use the Google Flow extension, Gemini, Higgsfield, or the stick-man style in `facts-comic` mode.

## Safety and resumability

- Title-only invocation authorizes project-local files and local pipeline execution, including ComfyUI for `stickman` mode.
- Do not expose credentials or modify unrelated configuration.
- If a stage fails, preserve completed checkpoints and report the failing stage.
- If a final video already satisfies the selected workflow, return it instead of rebuilding it.
