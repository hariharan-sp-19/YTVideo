---
name: storyvideo-from-title
description: "Create or resume StoryVideo projects in two formats: 16:9 cinematic 2D-comic videos generated locally with Z-Image Turbo (Google Flow extension available as an alternative) or local vertical shorts (stick-man or fact-painting style) generated with Z-Image Turbo."
---

# StoryVideo from Title

Create or resume a StoryVideo in this repository. Use the current Codex model for story and image-prompt writing. Preserve completed artifacts unless regeneration is explicitly requested.

## Choose the workflow

Accept these modes:

1. `comic-prompts` (alias: `prompts`) — From a title, create narration, audio, alignment, scene plan, 16:9 cinematic 2D-comic prompts, generate the images locally with Z-Image Turbo, and render the final video. See "Google Flow alternative" below if the user wants Flow-generated images instead.
2. `comic-finish` (alias: `finish`) — Validate an existing comic project (local images or Flow-supplied images) and render the final 16:9 video locally.
3. `facts-comic` (alias: `shorts`, `facts`) — From a "did you know"-style fact title, create a complete vertical short in a modern comic-illustration painting style, generate its images locally with Z-Image Turbo, and render it. The finished video must not exceed one minute.

If the user does not specify a mode, ask whether they want `comic-prompts`, `comic-finish`, or `facts-comic`. Require a title for `comic-prompts` and `facts-comic`. For `comic-finish`, accept the project slug or original title and resolve the existing project.

These are separate workflows. Never use 9:16 for the comic workflows, and never use 16:9 for the facts-comic workflow.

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

## Comic workflow: local Z-Image Turbo (default), 16:9

Use this for historical, factual, and other verifiable-story videos in the cinematic 2D comic-book style — short (3–4 minute) or long-form, based on how much the title/topic can honestly support.

### `comic-prompts`

1. Read `pipeline/masterPrompts/storyscript.txt` and write a factual, engaging narration. Research factual claims when needed and keep citations out of narration. If the topic is forward-looking or otherwise not fully verifiable (predictions, forecasts, speculation), ground it in real, verifiable current facts and named, attributed predictions, and clearly distinguish confirmed fact from projection in the narration itself — never assert an unverifiable future claim as settled fact.
2. Target no more than 3,000 words; the absolute hard ceiling is 3,500 words. Pick a length that actually fits the story being told — a short discovery-style piece can be a few hundred words, a fuller narrative can use most of the ceiling — rather than defaulting to either extreme.
3. Run audio, alignment, and scene planning.
4. Read `pipeline/masterPrompts/comic_painterly_16x9.txt` and write painterly digital-painting comic-illustration prompts for every scene (this is the style actually proven in prior 16:9 comic projects, such as `gd-naidu-life-story` and `trial-of-galileo` — not the older `sketch.txt` cel-shaded ink style, which remains available if a project specifically asks for it). Hold the same scene and background across consecutive scenes that describe the same moment or beat, changing only pose, expression, or one added element, rather than inventing a new scene for every short line.
5. Every image prompt must specify `full-bleed widescreen composition`, preserve character and period continuity, and contain no visible text or captions. Do not depict named real living people by realistic likeness — represent them as generic, unnamed figures in the appropriate setting (a researcher, an executive at a podium) instead of attempting to render their actual face.
6. Generate images only through local ComfyUI using `pipeline/comfy_workflow_api/image_z_image_turbo.json`, `z_image_turbo_bf16.safetensors`, 1280x720 output, 8 steps, CFG 1.0, `res_multistep`, and the `simple` scheduler.
7. Use `images/scene_<id padded to two digits>.png` as resumable checkpoints and skip existing non-empty images.
8. Confirm all expected images are valid non-empty 1280x720 PNGs, then render locally.
9. Verify the final MP4 exists, is non-empty, and is 16:9.
10. Update the tracker (see "Track the finished video" below).

Do not call Gemini or Higgsfield in `comic-prompts`.

#### Google Flow alternative

If the user specifically wants Google Flow-generated images instead of local Z-Image Turbo for a comic project, stop after step 5 instead of generating locally. Tell the user to load `scenes/scene_plan.json` in `extension/flow-image-batch-extension`, select 16:9 in Google Flow, and save results as `images/scene_<id padded to two digits>.png`. Then resume with `comic-finish`.

### `comic-finish`

1. Require a completed scene plan and one non-empty image for every scene (from either generation path).
2. Verify that each image is 16:9. Report missing or incorrectly shaped images instead of silently stretching them.
3. Run the local renderer:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> render
```

4. Verify `projects/<slug>/final/<slug>.mp4` exists and is non-empty.
5. Update the tracker (see "Track the finished video" below).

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
9. Update the tracker (see "Track the finished video" below).

Do not use the Google Flow extension, Gemini, or Higgsfield in `facts-comic` mode.

## Track the finished video

After the final MP4 exists and passes its mode's verification step, add or update its row in `video_tracker_updated.xlsx`:

1. Write a title (a short, scroll-stopping headline), a description (2–3 short paragraphs: a hook that mirrors the video's opening, a detail paragraph, and a closing call-to-action line — "Follow for more..." for a short, "Subscribe for more deep dives into..." for a long-form video), and about 20 comma-separated hashtags with no `#` symbols. Match the voice and format of the existing tracker rows.
2. Save that as a small JSON file, `{"title": ..., "description": ..., "hashtags": ...}`, and run:

```powershell
.\.venv\Scripts\python.exe -m pipeline.update_tracker <slug> --metadata-json <path-to-json>
```

`Format` and `Duration` are always derived from the actual rendered video via ffprobe inside the script — never type those by hand. This adds a new row (or updates an existing one) with `Uploaded` left `FALSE`; only `pipeline/upload_youtube.py` changes that, after a real upload.

If this fails with a permission error, the tracker is open in Excel — ask the user to close it and retry.

## Safety and resumability

- Title-only invocation authorizes project-local files and local pipeline execution.
- Do not expose credentials or modify unrelated configuration.
- If a stage fails, preserve completed checkpoints and report the failing stage.
- If a final video already satisfies the selected workflow, return it instead of rebuilding it.
