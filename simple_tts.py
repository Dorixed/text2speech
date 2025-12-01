#!/usr/bin/env python3
from pathlib import Path
import argparse

from TTS.api import TTS


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert text (file) to speech with Coqui TTS")
    parser.add_argument("text_file", type=Path, help="Path to input .txt file")
    parser.add_argument("output_wav", type=Path, help="Where to write the generated audio")
    parser.add_argument(
        "--model",
        default="tts_models/en/ljspeech/tacotron2-DDC",
        help="Coqui model name; see https://huggingface.co/coqui-ai",
    )
    args = parser.parse_args()

    text = args.text_file.read_text(encoding="utf-8").strip()
    if not text:
        raise SystemExit("Input text file is empty")

    tts = TTS(model_name=args.model)
    tts.tts_to_file(text=text, file_path=str(args.output_wav))


if __name__ == "__main__":
    main()
