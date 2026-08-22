import json
import whisperx
import torch


def align_audio(project):
    if not project.narration.exists():
        raise FileNotFoundError(
            f"Narration file not found: {project.narration}"
        )

    project.timestamps_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    device = "cuda" if torch.cuda.is_available() else "cpu"

    print("\n[2/5] Aligning narration")
    print(f"Device : {device}")

    if device == "cuda":
        print(
            f"GPU    : "
            f"{torch.cuda.get_device_name(0)}"
        )

    model_name = project.get_config(
        "alignment",
        "model",
        "small"
    )

    batch_size = project.get_config(
        "alignment",
        "batch_size",
        8
    )

    compute_type = (
        "float16"
        if device == "cuda"
        else "int8"
    )

    print(f"Model  : {model_name}")

    model = whisperx.load_model(
        model_name,
        device,
        compute_type=compute_type,
    )

    audio = whisperx.load_audio(
        str(project.narration)
    )

    result = model.transcribe(
        audio,
        batch_size=batch_size,
    )

    language = result["language"]

    print(f"Language detected: {language}")

    model_a, metadata = (
        whisperx.load_align_model(
            language_code=language,
            device=device,
        )
    )

    aligned = whisperx.align(
        result["segments"],
        model_a,
        metadata,
        audio,
        device,
        return_char_alignments=False,
    )

    output = {
        "language": language,
        "segments": aligned["segments"],
        "word_segments": aligned["word_segments"],
    }

    with open(
        project.timestamps,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            output,
            f,
            indent=2,
            ensure_ascii=False,
        )

    print(
        f"Timestamps saved: "
        f"{project.timestamps}"
    )

    return project.timestamps