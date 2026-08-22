import shutil
import subprocess
from pathlib import Path


VIBEVOICE_DIR = Path(r"D:\Projects\VibeVoice")
VIBEVOICE_PYTHON = (
    VIBEVOICE_DIR / ".venv" / "Scripts" / "python.exe"
)
QWEN_TTS_PYTHON = Path(r"D:\Projects\qwen-tts\Scripts\python.exe")
QWEN_TTS_RUNNER = Path(__file__).with_name("qwen_tts_inference.py")


def generate_audio(project):
    engine = project.get_config("tts", "engine", "vibevoice")

    if engine == "vibevoice":
        return generate_vibevoice(project)

    if engine in ("qwen", "qwen3_tts"):
        return generate_qwen_tts(project)

    raise ValueError(
        f"Unsupported TTS engine: {engine}"
    )


def generate_vibevoice(project):
    model = project.get_config(
        "tts",
        "model",
        "microsoft/VibeVoice-Realtime-0.5B"
    )

    speaker = project.get_config(
        "tts",
        "voice",
        "James"
    )

    project.audio_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    if not VIBEVOICE_PYTHON.exists():
        raise FileNotFoundError(
            f"VibeVoice Python not found: {VIBEVOICE_PYTHON}"
        )

    command = [
        str(VIBEVOICE_PYTHON),
        "demo/streaming_inference_from_file.py",
        "--model_path",
        model,
        "--txt_path",
        str(project.story),
        "--speaker_name",
        speaker,
    ]

    print("\n[1/5] Generating narration")
    print(f"Engine : VibeVoice")
    print(f"Voice  : {speaker}")
    print(f"Model  : {model}")

    result = subprocess.run(
        command,
        cwd=VIBEVOICE_DIR,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "VibeVoice generation failed."
        )

    output_dir = VIBEVOICE_DIR / "outputs"

    generated_files = list(
        output_dir.glob("*.wav")
    )

    if not generated_files:
        raise FileNotFoundError(
            "VibeVoice completed but no WAV was found."
        )

    newest = max(
        generated_files,
        key=lambda p: p.stat().st_mtime
    )

    shutil.copy2(
        newest,
        project.narration
    )

    print(
        f"Narration saved: "
        f"{project.narration}"
    )

    return project.narration


def generate_qwen_tts(project):
    python_executable = Path(project.get_config("tts", "python", str(QWEN_TTS_PYTHON)))
    model = project.get_config(
        "tts", "model", "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
    )
    voice = project.get_config("tts", "voice", "Ryan")
    language = project.get_config("tts", "language", "English")
    instruct = project.get_config("tts", "instruct", "")
    device = project.get_config("tts", "device", "cuda:0")
    dtype = project.get_config("tts", "dtype", "bfloat16")
    attention = project.get_config("tts", "attention", "sdpa")

    if not python_executable.exists():
        raise FileNotFoundError(f"Qwen TTS Python not found: {python_executable}")

    project.audio_dir.mkdir(parents=True, exist_ok=True)
    command = [
        str(python_executable), str(QWEN_TTS_RUNNER),
        "--model", model, "--text-file", str(project.story.resolve()),
        "--output", str(project.narration.resolve()), "--voice", voice,
        "--language", language, "--device", device, "--dtype", dtype,
        "--attention", attention,
    ]
    if instruct:
        command.extend(["--instruct", instruct])

    print("\n[1/5] Generating narration")
    print("Engine : Qwen3-TTS")
    print(f"Model  : {model}")
    print(f"Voice  : {voice}")
    print(f"Style  : {instruct or 'default'}")

    result = subprocess.run(command)
    if result.returncode != 0:
        raise RuntimeError(f"Qwen3-TTS generation failed with exit code {result.returncode}.")
    if not project.narration.exists():
        raise FileNotFoundError(f"Qwen3-TTS did not create: {project.narration}")

    print(f"Narration saved: {project.narration}")
    return project.narration
