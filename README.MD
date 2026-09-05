# YTVideo

YTVideo turns a written story into a narrated, illustrated MP4 video. It uses
local AI tools to generate narration, align speech to timestamps, plan visual
scenes, generate an image for each scene, and render the result with FFmpeg.

The pipeline uses:

- VibeVoice or Qwen3-TTS for narration
- WhisperX for speech alignment
- Ollama for writing image prompts
- ComfyUI for image generation
- FFmpeg for final video rendering

## How it works

The pipeline has six stages:

1. `generate_audio` reads `story.txt` and creates `audio/narration.wav`.
2. `align_audio` aligns the narration and creates
   `timestamps/timestamps.json`.
3. `create_scene_plan` converts aligned speech segments into
   `scenes/scene_plan.json`.
4. `generate_image_prompts` asks Ollama for one visual prompt per scene.
5. `generate_images` sends those prompts to ComfyUI and saves numbered PNGs.
6. `render_video` displays each image at its narration timestamp and creates
   `final/<project-name>.mp4`.

Every stage saves its result, so you can inspect or edit intermediate files and
resume without regenerating the entire project.

## Prerequisites

The current setup targets Windows and PowerShell. A CUDA-capable NVIDIA GPU is
strongly recommended for TTS, WhisperX, and image generation.

Install:

- Python 3.10 or 3.11
- Git
- FFmpeg, including `ffmpeg` and `ffprobe` on `PATH`
- Ollama
- ComfyUI with an SDXL-compatible checkpoint
- VibeVoice or Qwen3-TTS
- Current NVIDIA drivers and CUDA-compatible PyTorch for GPU acceleration

Verify the command-line tools:

```powershell
python --version
ffmpeg -version
ffprobe -version
ollama --version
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

## Set up Ollama

Start Ollama and install the model named in `config.json`. The current setting
uses:

```powershell
ollama pull gemma4:12b
ollama serve
```

If that name refers to a custom local model, create or install it first, or set
`image_prompt_generation.model` to a model shown by `ollama list`. The default
API endpoint is `http://localhost:11434/api/chat`.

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

## Optional Gemini image generation

Set `images.engine` in `config.json` to `"gemini"` to generate scene images
with the Gemini API instead of local ComfyUI. The API key is read only from the
environment:

```powershell
$env:GEMINI_API_KEY = "your-api-key"
.\.venv\Scripts\python.exe -c "from pipeline.project import StoryProject; from pipeline.generate_images import generate_images; generate_images(StoryProject(r'projects\meditation'))"
```

The `gemini` configuration controls the model, 16:9 output, timeout, retries,
and spacing between requests. The default 120-second interval is conservative
for a one-request-per-minute limit. Existing `scene_XX.png` files are skipped
when `images.overwrite` is false, so rerunning the command resumes at the first
missing scene. Transient 429 and server errors use exponential backoff. Check
the active model quota in Google AI Studio because limits are applied per
project and can change by account tier.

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
- `image_prompt_generation`: Ollama model and master prompt
- `visual_style`: visual guidance and negative prompt
- `images`: Z-Image workflow, dimensions, and sampling options
- `comfyui`: API endpoint and output directory

Workflow names are resolved from `pipeline/comfy_workflow_api`. Master-prompt
names are resolved from `pipeline/masterPrompts`.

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

Stage calls are controlled in `main.py`. Currently, stages 1–5 are commented
out and only `render_video(project)` runs. This is useful when all intermediate
assets already exist.

For a new project, enable all six calls:

```python
generate_audio(project)
align_audio(project)
create_scene_plan(project)
generate_image_prompts(project)
generate_images(project)
render_video(project)
```

To resume after editing `scene_plan.json`, enable only:

```python
generate_images(project)
render_video(project)
```

Rerunning `create_scene_plan` replaces existing image prompts. Image generation
skips existing scene images while `images.overwrite` is false; set it to true
only when every selected scene should be regenerated.

## Run a project

Activate the main environment, start the external services needed by the
enabled stages, and run:

```powershell
.\.venv\Scripts\Activate.ps1
python main.py ".\projects\my_story"
```

For an existing project:

```powershell
python main.py ".\projects\apollo11"
```

The result is saved as
`projects/<project-name>/final/<project-name>.mp4`.

## Review and correct a video

- Edit `timestamps/timestamps.json` when speech boundaries are wrong.
- Edit narration, timing, or prompts in `scenes/scene_plan.json`.
- Replace a poor image with the corresponding `images/scene_NN.png`.
- Run only `render_video(project)` after timing or image changes.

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

### Ollama requests fail

Confirm Ollama is running and the configured model appears in:

```powershell
ollama list
```

### CUDA runs out of memory

Reduce `alignment.batch_size`, use a smaller WhisperX or TTS model, reduce image
dimensions, or run GPU-heavy stages separately.

### Images do not match narration

Compare the image's `scene_id`, `narration`, and `image_prompt` in
`scene_plan.json`, then regenerate or replace that numbered image. If every
later image is shifted, inspect scene start timestamps and rerun the renderer.
