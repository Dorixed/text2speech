#!/usr/bin/env python3
from pathlib import Path
import argparse
import subprocess
import sys

from TTS.api import TTS

SENTINEL = "END"


def _prompt_for_text() -> str:
    print(
        f"Enter/paste text. Press Enter after each line. "
        f"When finished, type {SENTINEL!r} on a line by itself and press Enter."
    )
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == SENTINEL:
            break
        lines.append(line)
    return "\n".join(lines).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert text to speech with Coqui TTS")
    text_source = parser.add_mutually_exclusive_group(required=False)
    text_source.add_argument("text_file", nargs="?", type=Path, help="Path to input .txt file")
    text_source.add_argument("-t", "--text", help="Text to synthesize (quotes recommended)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("output.wav"),
        help="Where to write the generated audio (default: output.wav)",
    )
    parser.add_argument(
        "--model",
        default="tts_models/en/ljspeech/tacotron2-DDC",
        help="Coqui model name; see https://huggingface.co/coqui-ai",
    )
    parser.add_argument(
        "--no-play",
        action="store_true",
        help="Skip automatically opening the saved audio file",
    )
    args = parser.parse_args()

    if args.text_file:
        text = args.text_file.read_text(encoding="utf-8").strip()
    elif args.text:
        text = args.text.strip()
    else:
        text = _prompt_for_text()

    if not text:
        raise SystemExit("No text provided.")

    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    tts = TTS(model_name=args.model)
    tts.tts_to_file(text=text, file_path=str(output))
    print(f"Saved audio to {output}")

    if not args.no_play:
        _open_in_default_player(output)


def _open_in_default_player(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    elif sys.platform.startswith("win"):
        subprocess.run(["powershell", "-Command", f'Start-Process "{path}"'], check=False)
    else:  # linux and others
        subprocess.run(["xdg-open", str(path)], check=False)


if __name__ == "__main__":
    main()
