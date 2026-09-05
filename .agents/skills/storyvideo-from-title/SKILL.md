---
name: storyvideo-from-title
description: "Create or resume a local StoryVideo from a title in one of three modes: story through image prompts, image generation through final video, or the complete title-to-video workflow. Uses GPT-5.6 Sol for writing, local Python for audio/alignment/rendering, and Higgsfield Nano Banana 2 for images."
---

# StoryVideo from Title

Turn a title into a finished video in the current StoryVideo repository. Use the current Codex model for story and visual-prompt writing; when model selection is available, preserve `gpt-5.6-sol` as the requested model.

## Select a run mode

Accept these modes:

1. `prompts` — Run story generation through completed image prompts, then stop before Higgsfield image generation.
2. `finish` — Start from an existing completed scene plan, generate missing images, and render the final video.
3. `full` — Run the complete workflow from title through final video.

If the user does not specify a mode, ask them to choose `prompts`, `finish`, or `full`. Require a title for `prompts` and `full`. For `finish`, accept either the project name or its original title and resolve the existing project without creating a new one.

Run only the stages included by the selected mode:

| Stage | `prompts` | `finish` | `full` |
|---|---:|---:|---:|
| Story script | yes | no | yes |
| Local audio | yes | no | yes |
| Local alignment | yes | no | yes |
| Scene plan | yes | no | yes |
| GPT-5.6 Sol image prompts | yes | validate only | yes |
| Higgsfield images | no | yes | yes |
| Local final render | no | yes | yes |

## Inputs and project identity

- Require only a story title. Infer a filesystem-safe, concise project slug and use `projects/<slug>`.
- If that project exists, resume it. Do not overwrite completed artifacts unless the user explicitly requests regeneration.
- Create the project directory before writing its first artifact.

## Ordered workflow

### 1. Write the story

- Read `pipeline/masterPrompts/storyscript.txt` completely and apply it to the title.
- Research factual claims when the topic needs verification. Prefer primary or authoritative sources.
- Write only narration intended for speech to `projects/<slug>/story.txt`; do not put headings, citations, URLs, or fact-check notes in the narrated file.
- If research notes are useful, keep them only in `projects/<slug>/research_notes.md`; never append them to `story.txt`.
- Aim for a natural 3–4 minute spoken script and no more than 3,000 words unless the user requests a shorter result. Count the final narration words before saving. An output above 3,500 words is invalid under all circumstances; revise it down before continuing to audio generation.
- If a non-empty `story.txt` already exists, preserve it and continue.

### 2. Run the local preparation stages

Run each missing stage in order with the repository virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> audio
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> align
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> scene-plan
```

Treat these as checkpoints:

- `audio/narration.wav`
- `timestamps/timestamps.json`
- `scenes/scene_plan.json`

Skip a checkpoint that already exists and is non-empty. If a stage fails, report the failing stage and preserve earlier outputs.

### 3. Write image prompts with GPT-5.6 Sol

- Read `pipeline/masterPrompts/sketch.txt` completely.
- Load the full story and `scenes/scene_plan.json`.
- Fill only missing or blank `image_prompt` fields. Preserve every other field and scene order.
- Apply the prompt contract independently to each narration scene while maintaining recurring people, locations, era details, palette, and visual style across the full story.
- Write valid UTF-8 JSON atomically after each completed group of prompts so interruption is resumable.
- Validate that every scene has one non-empty prompt before image generation.
- Do not call the Ollama-based `pipeline.generate_image_prompts` for this workflow; the current Codex GPT-5.6 Sol task is the prompt generator.

### 4. Generate images with Higgsfield

- Use the installed Higgsfield plugin, not `pipeline.generate_images`.
- Treat `images/scene_<scene_id padded to two digits>.png` as the completion checkpoint and skip existing non-empty files.
- Use Higgsfield model `nano_banana_2` (Nano Banana 2), `aspect_ratio: "16:9"`, and `resolution: "1k"` for every scene.
- Before the first paid submission, read the Higgsfield balance, estimate the total remaining Nano Banana 2 cost, and ask the user to approve the estimated spend. One approval covers that project's remaining images up to the stated estimate; ask again if the estimate increases.
- Never choose free-trial unlimited usage on the user's behalf. If the plugin asks whether to use unlimited generations or credits, ask the user.
- Submit independent prompts with the Higgsfield batch image tool in groups no larger than its declared limit. Preserve each scene ID as the batch index.
- Wait for submitted jobs to become terminal. Retry only transient failures; report content-policy, credit, or permanent failures without an endless loop.
- Download each completed image result into the matching project image path. Convert to RGB PNG when necessary and write atomically.
- Confirm every expected scene image exists and is non-empty before rendering.

### 5. Render locally

Run:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\<slug> render
```

Verify `projects/<slug>/final/<slug>.mp4` exists and is non-empty, then return its absolute clickable path.

## Safety and resumability

- Title-only invocation authorizes local project creation and local pipeline execution. It does not pre-authorize paid Higgsfield generations.
- Never expose API keys, tokens, or plugin credentials.
- Preserve existing story, audio, timestamps, scene plans, images, and final videos unless regeneration is explicit.
- Do not modify global `config.json` merely to run this workflow.
- If the final video already exists and all checkpoints are complete, report it instead of rebuilding it.