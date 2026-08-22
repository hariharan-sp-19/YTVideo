"""Isolated Qwen3-TTS inference process used by generate_audio.py."""

import argparse
from pathlib import Path

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


DTYPES = {
    "bfloat16": torch.bfloat16,
    "float16": torch.float16,
    "float32": torch.float32,
}


def parse_args():
    parser = argparse.ArgumentParser(description="Generate a WAV with Qwen3-TTS")
    parser.add_argument("--model", required=True)
    parser.add_argument("--text-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--voice", default="Ryan")
    parser.add_argument("--language", default="English")
    parser.add_argument("--instruct", default="")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--dtype", choices=DTYPES, default="bfloat16")
    parser.add_argument("--attention", default="sdpa")
    return parser.parse_args()


def main():
    args = parse_args()
    text = Path(args.text_file).read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Story text is empty: {args.text_file}")

    model = Qwen3TTSModel.from_pretrained(
        args.model,
        device_map=args.device,
        dtype=DTYPES[args.dtype],
        attn_implementation=args.attention,
    )
    supported = model.get_supported_speakers()
    if supported and args.voice.casefold() not in {v.casefold() for v in supported}:
        raise ValueError(
            f"Voice '{args.voice}' is not supported by {args.model}. "
            f"Choose one of: {', '.join(supported)}"
        )

    wavs, sample_rate = model.generate_custom_voice(
        text=text,
        language=args.language,
        speaker=args.voice,
        instruct=args.instruct,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(output, wavs[0], sample_rate)


if __name__ == "__main__":
    main()
