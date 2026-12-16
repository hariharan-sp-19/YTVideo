# YTVideo

YTVideo turns a written story into a narrated, illustrated MP4 video. It uses
local AI tools to generate narration, align speech to timestamps, plan visual
scenes, generate an image for each scene, and render the result with FFmpeg,
optionally mixing in background music and burning in dynamic word-by-word
captions on vertical videos.

I started this as a side project : Here is my youtube channel
https://www.youtube.com/@ExplainedInPanels

The pipeline uses:

- VibeVoice or Qwen3-TTS for narration
- WhisperX for speech alignment
- An LLM agent (Claude or Codex, via the `storyvideo-from-title` skill) for
  writing narration and image prompts directly into project files
- ComfyUI for image generation
- FFmpeg for final video rendering, music mixing, and caption burn-in

## How it works

The pipeline has five automated stages, run through `main.py` or
`pipeline/run_stage.py`:

1. `audio` (`generate_audio`) reads `story.txt` and creates
   `audio/narration.wav`.
2. `align` (`align_audio`) aligns the narration and creates
   `timestamps/timestamps.json`.
3. `scene-plan` (`create_scene_plan`) converts aligned speech segments into
   `scenes/scene_plan.json`, with each scene's `image_prompt` left blank.
4. `images` (`generate_images`) sends the scene prompts to ComfyUI and saves
   numbered PNGs.
5. `render` (`render_video`) displays each image at its narration timestamp,
   optionally mixes in background music, burns in dynamic captions for
   vertical (9:16) videos, and creates `final/<project-name>.mp4`.

Between stages 3 and 4, an agent (Claude Code or Codex, via the
`storyvideo-from-title` skill in `.agents/skills/`) writes `story.txt` and
fills in every scene's `image_prompt` directly — there is no separate
LLM-calling pipeline stage for this anymore. See
[Writing narration and image prompts](#writing-narration-and-image-prompts)
below.

Every stage saves its result, so you can inspect or edit intermediate files and
resume without regenerating the entire project.

The project supports two primary production workflows:

- **2D comic:** title to prompts, generate images locally with Z-Image Turbo
  (or with the Google Flow extension) at 16:9, then render locally.
- **Facts short:** title to a video under one minute, generating
  images locally with Z-Image Turbo at 768x1344 (9:16).

## Prerequisites

The current setup targets Windows and PowerShell. A CUDA-capable NVIDIA GPU is
strongly recommended for TTS, WhisperX, and image generation.

Install:

- Python 3.10 or 3.11
- Git
- FFmpeg (built with `libass`), including `ffmpeg` and `ffprobe` on `PATH`
- ComfyUI with an SDXL-compatible checkpoint
- VibeVoice or Qwen3-TTS
- Current NVIDIA drivers and CUDA-compatible PyTorch for GPU acceleration

Verify the command-line tools:

```powershell
python --version
ffmpeg -version
ffprobe -version
```

## Install the main Python environment

From the repository root:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Install PyTorch using the command appropriate for your CUDA version or CPU from
the official PyTorch installation selector. Then install the direct Python
dependencies:

```powershell
pip install requests whisperx
```

Verify the environment:

```powershell
python -c "import torch; print(torch.__version__); print(torch.cuda.is_available())"
python -c "import whisperx, requests; print('Core dependencies available')"
```

The first alignment run may download Whisper and language-alignment models.

## Writing narration and image prompts

There is no automated LLM stage for narration or image prompts. Instead, an
agent (Claude Code or Codex/ChatGPT) writes them directly by following the
`storyvideo-from-title` skill in `.agents/skills/storyvideo-from-title/`:

- `SKILL.md` describes each production mode (`comic-prompts`, `comic-finish`,
  `facts-comic`), including narration length,
  hook requirements, and the master prompt file to follow for image style.
- `agents/openai.yaml` and `agents/claude.yaml` describe the same skill for
  Codex/ChatGPT-style agent runtimes that auto-discover `.agents/skills/` —
  both point at the same `SKILL.md`. Claude Code itself does not read this
  directory; in a Claude Code session, use the `/video-*` slash commands
  below instead, or just describe what you want in plain language and the
  agent will read `SKILL.md` from the repo.

To run it yourself in an agent session, ask it to use the
`storyvideo-from-title` skill with a title and a mode (or let it ask which
mode to use). It writes `story.txt`, runs the `audio`, `align`, and
`scene-plan` stages, then fills in every scene's `image_prompt` in
`scenes/scene_plan.json` before handing off to `images` and `render`.

### Claude Code slash commands

`.claude/commands/` has one command per production mode, each a thin wrapper
that points Claude Code at the right `SKILL.md` mode with your argument as
the title/topic:

- `/video-comic <title>` — 16:9 comic-style (`comic-prompts` mode)
- `/video-facts <topic>` — 9:16 "did you know" fact short
- `/video-resume <slug>` — continue a project that stalled partway through
- `/video-upload <slug|all>` — upload finished videos via `pipeline/upload_youtube.py`
  (dry-run first, defaults to private, never runs without confirming with you)

The master prompt files under `pipeline/masterPrompts/` (`comic_painterly_16x9.txt`
for the 16:9 comic style, `facts_comic_9x16.txt` for the 9:16 painterly style,
and `storyscript.txt` for narration structure) are style references for the agent to read, not
inputs to an API call.

## Set up ComfyUI

Install and start ComfyUI separately. Image generation uses Z-Image-Turbo only:

- API server: `http://127.0.0.1:8188`
- Output directory: `D:\Projects\ComfyUI\output`
- Diffusion model: `z_image_turbo_bf16.safetensors`
- Text encoder: `qwen_3_4b.safetensors`
- VAE: `ae.safetensors`
- Workflow: `pipeline/comfy_workflow_api/image_z_image_turbo.json`

If ComfyUI is installed elsewhere, update `comfyui.output_dir` in `config.json`.
The pipeline validates the Z-Image graph by node types and connections rather
than relying on numeric node IDs.

## Optional Google Flow image extension

The repository includes the unpacked Chrome extension
`extension/flow-image-batch-extension`. It provides an alternative to the
ComfyUI image-generation stage by submitting the prompts from a scene plan to
an open Google Flow project and downloading the results as correctly numbered
scene images.

Use this route when you want Google Flow to generate the images:

1. Run the pipeline through `generate_image_prompts(project)` so that
   `projects/<name>/scenes/scene_plan.json` contains an `image_prompt` for every
   scene.
2. In Chrome, open `chrome://extensions`.
3. Enable **Developer mode**.
4. Click **Load unpacked** and select
   `extension/flow-image-batch-extension`.
5. Open a Google Flow project at `https://flow.google.com/` and choose
   the desired image model, aspect ratio, and other settings in Flow.
6. Open the extension and click **Choose output folder**. Select the existing
   `projects/<name>/images` folder.
7. Select `projects/<name>/scenes/scene_plan.json` as the scene-plan JSON.
8. Set **Start scene** and **Scenes to run**. Start with one scene to verify the
   setup, then run the remaining batch.
9. Keep the Flow tab open and visible until the batch finishes.
10. After the images are downloaded, skip `generate_images(project)` and run
    `render_video(project)`.

The extension names downloads `scene_01.png`, `scene_02.png`, and so on using
each entry's `scene_id`, which is the format expected by the renderer. Existing
files with the same names can be overwritten.

Chrome asks for permission to debug the active Flow tab. The extension uses the
debugger permission to provide trusted keyboard input and click Flow's Create
button. It also uses folder access to save images directly without displaying a
Save As dialog for every scene. Only load unpacked extension code that you have
reviewed and trust.

The extension waits for a newly created Flow image and ignores image tiles that
were already present. After saving each image, it waits 90 seconds before
preparing the next generation; no delay is added after the final scene. It
stops at the first failure and reports the affected scene ID. To resume, reopen
the popup, set **Start scene** to that scene, choose the number of remaining
scenes, and start another batch. It does not bypass Google Flow credits, rate
limits, account requirements, or safety policies.

The extension relies on Google Flow's current page structure. If Flow changes
its URL, prompt editor, Create button, or generated-image markup, its selectors
may need to be updated. See the
[extension quick-start](extension/flow-image-batch-extension/README.md) for its
focused usage guide.

## Set up narration

Select the backend through `tts.engine` in `config.json`.

### VibeVoice

The shared config currently uses:

```json
"tts": {
  "engine": "vibevoice",
  "voice": "James",
  "model": "microsoft/VibeVoice-Realtime-0.5B"
}
```

`pipeline/generate_audio.py` expects a separate VibeVoice checkout at
`D:\Projects\VibeVoice` and its interpreter at
`D:\Projects\VibeVoice\.venv\Scripts\python.exe`. Install VibeVoice and its
dependencies according to its instructions, or change `VIBEVOICE_DIR` in that
file to match your installation.

### Qwen3-TTS

Create a separate environment containing `qwen-tts`, PyTorch, and SoundFile,
then configure its interpreter:

```json
"tts": {
  "engine": "qwen3_tts",
  "python": "D:\\Projects\\qwen-tts\\Scripts\\python.exe",
  "model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
  "voice": "Ryan",
  "language": "English",
  "instruct": "Calm, confident documentary narration with measured pacing.",
  "device": "cuda:0",
  "dtype": "bfloat16",
  "attention": "sdpa"
}
```

The 1.7B model supports delivery instructions. The smaller 0.6B CustomVoice
model is lighter but does not use `instruct`.

## Global configuration

All projects use the repository-level `config.json`; project folders do not
need their own config files. Its main sections are:

- `tts`: narration engine, model, and voice
- `alignment`: WhisperX model and batch size
- `images`: Z-Image workflow, dimensions, and sampling options
- `comfyui`: API endpoint and output directory
- `music`: optional background music mixing for `render_video`

Workflow names are resolved from `pipeline/comfy_workflow_api`. Master-prompt
names are resolved from `pipeline/masterPrompts` (used as agent style
references, see
[Writing narration and image prompts](#writing-narration-and-image-prompts)).

Switching between a 9:16 short and a 16:9 long-form video only changes
`images.width` and `images.height` (768x1344 vs. 1280x720) — everything else,
including captions, adapts automatically based on the generated image's
aspect ratio. Every scene is a static image held for its narration duration
(no pan/zoom).

### Background music

```json
"music": {
  "enabled": false,
  "track": "",
  "volume_db": -22
}
```

Disabled by default because no royalty-free tracks ship with this repo. To
enable it, set `enabled` to `true` and point `track` at an audio file (an
absolute path, or one relative to the project folder, e.g.
`"assets/music/theme.mp3"` for a per-project track shared across all
projects). `render_video` loops that track under the narration at
`volume_db` (in dB, so a more negative number is quieter) and stops it exactly
when the narration ends — narration volume is left untouched. Source your own
licensed or royalty-free music; this repo does not include any.

### Dynamic captions

Vertical (9:16) videos automatically get white, bold, word-by-word captions
burned in from the WhisperX word timestamps — no configuration needed. This is
handled by `pipeline/generate_captions.py` and applied inside `render_video`
whenever the rendered image is taller than it is wide. 16:9 long-form videos
are left caption-free.

## Create a project

Create a folder under `projects` with a UTF-8 `story.txt`:

```text
projects/
  my_story/
    story.txt
```

The folder name becomes the project name and video filename. The generated
layout is:

```text
projects/my_story/
  story.txt
  audio/narration.wav
  timestamps/timestamps.json
  scenes/scene_plan.json
  images/scene_01.png
  images/scene_02.png
  final/images.txt
  final/my_story.mp4
```

## Choose which stages to run

`main.py` takes the stages to run as a command-line flag instead of commented
Python calls. The five stages, in order, are: `audio`, `align`, `scene-plan`,
`images`, `render`.

For a brand new project (after `story.txt` exists but before an agent has
filled in image prompts, run only through `scene-plan`, let the agent write
prompts, then run the rest):

```powershell
python main.py ".\projects\my_story" --stages audio,align,scene-plan
# ... agent fills in scenes/scene_plan.json's image_prompt fields here ...
python main.py ".\projects\my_story" --stages images,render
```

Omitting `--stages` runs every stage in order. `--from-stage images` runs
`images` and everything after it — handy for resuming after images finish
generating. Rerunning `create_scene_plan` replaces existing image prompts.
Image generation skips existing scene images while `images.overwrite` is
false; set it to true only when every selected scene should be regenerated.

To run exactly one stage instead, use `pipeline/run_stage.py`:

```powershell
.\.venv\Scripts\python.exe -m pipeline.run_stage projects\my_story render
```

## Run a project

Activate the main environment, start the external services needed by the
enabled stages, and run:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py ".\projects\my_story"
```

For an existing project, to only re-render after changing images or
`scene_plan.json`:

```powershell
python main.py ".\projects\apollo11" --stages render
```

The result is saved as
`projects/<project-name>/final/<project-name>.mp4`.

## Track a finished video

`pipeline/update_tracker.py` adds or updates a project's row in
`video_tracker_updated.xlsx`. It always derives `Format` (`Short (9:16)` /
`Long-form (16:9)`) and `Duration` from the actual rendered video via
`ffprobe` — those two fields are never typed by hand. `Title`, `Description`,
and `Hashtags` are supplied by whoever calls it (normally the agent, as the
last step of each `storyvideo-from-title` mode — see "Track the finished
video" in `SKILL.md`).

```powershell
# metadata.json: {"title": "...", "description": "...", "hashtags": "a, b, c"}
.\.venv\Scripts\python.exe -m pipeline.update_tracker <slug> --metadata-json metadata.json
```

If the tracker is open in Excel, this fails with a permission error — close
the file and rerun.

## Upload finished videos to YouTube

`pipeline/upload_youtube.py` uploads a project's final video using the title,
description, and hashtags already recorded for it in `video_tracker_updated.xlsx`,
then marks that row's `Uploaded` column `TRUE` on success.

One-time setup (see the full walkthrough in the script's module docstring):
create a Google Cloud project, enable the YouTube Data API v3, create an OAuth
"Desktop app" client, and save the downloaded JSON as `youtube_client_secret.json`
in the repository root. Both that file and the `youtube_token.json` it generates
on first run are gitignored and never uploaded anywhere.

```powershell
# Preview what would be uploaded, without calling the API or requiring credentials
.\.venv\Scripts\python.exe -m pipeline.upload_youtube alphazero-alien-chess --dry-run
.\.venv\Scripts\python.exe -m pipeline.upload_youtube --all --dry-run

# Upload one finished video (opens a browser for sign-in on first run)
.\.venv\Scripts\python.exe -m pipeline.upload_youtube alphazero-alien-chess

# Upload every tracker row not yet marked Uploaded
.\.venv\Scripts\python.exe -m pipeline.upload_youtube --all
```

Every upload defaults to `--privacy private` (`config.json`'s
`youtube.default_privacy`) regardless of the flags above unless you pass
`--privacy unlisted` or `--privacy public` explicitly, so nothing goes public
without you choosing it. `--category` overrides the default category ID
(`27`, Education).

## Drip-release a daily batch (e.g. 24 shorts on a schedule)

`pipeline/schedule_youtube.py` uploads a batch of videos privately and lets
YouTube itself release each one publicly at its own scheduled time (via the
API's `publishAt` field), instead of anything needing to run at the exact
release moment. Two steps, so there's always a manual approval gate between
"uploaded" and "going public":

```powershell
# 1. Upload a batch as private, writes schedules/<date>.json
.\.venv\Scripts\python.exe -m pipeline.schedule_youtube upload-batch --slugs slug1,slug2,slug3 --dry-run
.\.venv\Scripts\python.exe -m pipeline.schedule_youtube upload-batch --slugs slug1,slug2,slug3

# 2. Review what's queued
.\.venv\Scripts\python.exe -m pipeline.schedule_youtube status --date 2026-09-24

# 3. Preview the release schedule, then confirm it for real
.\.venv\Scripts\python.exe -m pipeline.schedule_youtube approve --date 2026-09-24 --dry-run
.\.venv\Scripts\python.exe -m pipeline.schedule_youtube approve --date 2026-09-24
```

`approve` defaults to at most 4 releases per day, a slot every 180 minutes
starting at 11:00 `America/Los_Angeles` — once a day fills up, the rest of
the manifest rolls onto the next day(s), so a 24-video batch spreads across
~6 days instead of being dumped into one (override with `--per-day`,
`--start`, `--interval-minutes`, `--timezone`). Releasing too many Shorts on
the same day makes them compete with each other for reach, so keep `--per-day`
low unless you know the channel can sustain more. Nothing becomes scheduled
to go public until that command runs for real. The matching slash commands
are `/video-batch-upload` and `/video-batch-approve`.

**Important:** narration and image-prompt writing in this pipeline are
intentionally done by an agent, not a script (see "Writing narration and
image prompts" above) — so generating a fresh nightly batch of videos still
needs an agent session to actually run each night (e.g. a scheduled Claude
Code agent), not just this script. `schedule_youtube.py` only automates the
mechanical upload/release half once the videos already exist.

## Review and correct a video

- Edit `timestamps/timestamps.json` when speech boundaries are wrong.
- Edit narration, timing, or prompts in `scenes/scene_plan.json`.
- Replace a poor image with the corresponding `images/scene_NN.png`.
- Run only `python main.py <project> --stages render` after timing or image
  changes.

Image numbers must match their `scene_id`. Rendering fails for missing images or
invalid and out-of-order timestamps instead of silently producing a shifted
video.

## Troubleshooting

### `ffmpeg` or `ffprobe` is not recognized

Add FFmpeg's `bin` directory to `PATH`, open a new terminal, and verify both
commands using `ffmpeg -version` and `ffprobe -version`.

### ComfyUI is unavailable

Start ComfyUI, verify `comfyui.url`, and open
`http://127.0.0.1:8188/system_stats` to confirm its API is reachable.

### A generated ComfyUI image cannot be found

Ensure `comfyui.output_dir` points to the exact ComfyUI output directory. The
pipeline copies the API's returned file into the project's `images` directory.

### Captions are missing

Confirm `ffmpeg -version` lists `--enable-libass`. Missing captions on a
vertical video usually means the rendered image was accidentally wider than
tall (check `images.width`/`images.height`).

### CUDA runs out of memory

Reduce `alignment.batch_size`, use a smaller WhisperX or TTS model, reduce image
dimensions, or run GPU-heavy stages separately.

### Images do not match narration

Compare the image's `scene_id`, `narration`, and `image_prompt` in
`scene_plan.json`, then regenerate or replace that numbered image. If every
later image is shifted, inspect scene start timestamps and rerun the renderer.
