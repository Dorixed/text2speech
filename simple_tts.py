#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import argparse
import subprocess
import sys
import difflib
import tempfile
import re
import string
import math
from itertools import zip_longest

from TTS.api import TTS
_WORD_RE = re.compile(r"[\w']+")
_PUNCT_TRANSLATION_TABLE = str.maketrans('', '', string.punctuation)

SENTINEL = "END"


def _prompt_for_text(instructions: str | None = None) -> str:
    if instructions is None:
        instructions = (
            f"Enter/paste text. Press Enter after each line. "
            f"When finished, type {SENTINEL!r} on a line by itself and press Enter."
        )
    print(instructions)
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
        "--practice-model",
        help="Optional model name for the sentence-by-sentence practice voice",
    )
    parser.add_argument(
        "--no-play",
        action="store_true",
        help="Skip automatically opening the saved audio file",
    )
    parser.add_argument(
        "--no-quiz",
        action="store_true",
        help="Skip the transcription practice prompt",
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
        _maybe_replay(output)

    if not args.no_quiz:
        practice_model_name = args.practice_model or args.model
        if practice_model_name == args.model:
            practice_tts = tts
        else:
            print(f"Loading practice model {practice_model_name} …")
            practice_tts = TTS(model_name=practice_model_name)

        _sentence_practice_session(text, practice_tts, practice_model_name)


def _open_in_default_player(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    elif sys.platform.startswith("win"):
        subprocess.run(["powershell", "-Command", f'Start-Process "{path}"'], check=False)
    else:  # linux and others
        subprocess.run(["xdg-open", str(path)], check=False)


def _maybe_replay(path: Path) -> None:
    while True:
        try:
            response = input("Replay audio? [y/N]: ").strip().lower()
        except EOFError:
            return
        if response in {"y", "yes"}:
            _open_in_default_player(path)
        else:
            break


def _sentence_practice_session(full_text: str, tts: TTS, model_name: str) -> None:
    sentences = _split_sentences(full_text)
    if not sentences:
        return

    print(
        f"\nSentence practice session using voice '{model_name}' "
        f"({len(sentences)} sentence{'s' if len(sentences) != 1 else ''})."
    )
    stars_collected = 0
    index = 0

    while True:
        if index >= len(sentences):
            print("\nNo more sentences available.")
            while True:
                new_text = _prompt_for_text(
                    f"Enter a new paragraph to keep practicing (finish with {SENTINEL!r})."
                )
                if not new_text:
                    print("Ending practice session.")
                    return
                new_sentences = _split_sentences(new_text)
                if new_sentences:
                    sentences.extend(new_sentences)
                    print(
                        f"Added {len(new_sentences)} sentence"
                        f"{'s' if len(new_sentences) != 1 else ''}."
                    )
                    break
                print("No sentences detected. Please enter another paragraph or press Enter to quit.")
            continue

        sentence = sentences[index]
        print(f"\nSentence {index + 1}/{len(sentences)}: {sentence}")
        temp_audio = _synthesize_temp_audio(tts, sentence)
        try:
            _open_in_default_player(temp_audio)
            while True:
                try:
                    action = input("(r)eplay, (p)ractice, (n)ext, (q)uit: ").strip().lower()
                except EOFError:
                    return
                if action in {"r", "replay"}:
                    _open_in_default_player(temp_audio)
                elif action in {"p", "practice"}:
                    attempt = _prompt_for_text(
                        f"Type what you heard for sentence {index + 1}. Finish with {SENTINEL!r}."
                    )
                    if not attempt:
                        print("No response entered.")
                        continue
                    accuracy, annotated = _compare_transcription(sentence, attempt)
                    perfect = math.isclose(accuracy, 1.0, rel_tol=1e-9)
                    if perfect:
                        stars_collected += 1
                    meter = _format_accuracy_meter(accuracy)
                    star_indicator = " 🌟" if perfect else ""
                    print(
                        f"Accuracy: {meter} {accuracy * 100:.1f}%{star_indicator} "
                        f"(Stars: {stars_collected})"
                    )
                    print(f"Comparison: {annotated}")
                elif action in {"n", "next", ""}:
                    index += 1
                    break
                elif action in {"q", "quit"}:
                    return
                else:
                    print("Options: r=replay, p=practice, n=next, q=quit.")
        finally:
            temp_audio.unlink(missing_ok=True)


def _compare_transcription(reference: str, attempt: str) -> tuple[float, str]:
    ref_tokens, ref_norm = _tokenize_without_punctuation(reference)
    attempt_tokens, attempt_norm = _tokenize_without_punctuation(attempt)

    matcher = difflib.SequenceMatcher(None, attempt_norm, ref_norm, autojunk=False)
    annotated: list[str] = []
    correct = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            annotated.extend(ref_tokens[j1:j2])
            correct += (j2 - j1)
        elif tag == "insert":  # missing words
            annotated.extend("___" for _ in ref_tokens[j1:j2])
        elif tag == "delete":  # extra words typed
            annotated.extend(f"{tok}(x)" for tok in attempt_tokens[i1:i2])
        elif tag == "replace":
            attempts = attempt_tokens[i1:i2]
            refs = ref_tokens[j1:j2]
            for attempt_tok, ref_tok in zip_longest(attempts, refs):
                if attempt_tok is None:
                    annotated.append("___")
                else:
                    annotated.append(f"{attempt_tok}(x)")

    accuracy = (correct / len(ref_norm)) if ref_norm else 1.0
    return accuracy, " ".join(annotated)


def _tokenize_without_punctuation(text: str) -> tuple[list[str], list[str]]:
    original_tokens: list[str] = []
    normalized_tokens: list[str] = []
    for token in text.split():
        normalized = token.translate(_PUNCT_TRANSLATION_TABLE)
        if not normalized:
            continue
        original_tokens.append(token)
        normalized_tokens.append(normalized)
    return original_tokens, normalized_tokens


def _format_accuracy_meter(accuracy: float, slots: int = 10) -> str:
    slots = max(1, slots)
    filled = round(max(0.0, min(1.0, accuracy)) * slots)
    filled = min(filled, slots)
    return "■" * filled + "□" * (slots - filled)


def _split_sentences(text: str) -> list[str]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    # Capture sentences ending with .,!,?; keep punctuation attached.
    chunks = re.findall(r"[^.!?]+[.!?]?", cleaned)
    sentences = [chunk.strip() for chunk in chunks if chunk.strip()]
    return sentences or [cleaned]


def _synthesize_temp_audio(tts: TTS, sentence: str) -> Path:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        temp_path = Path(tmp.name)
    tts.tts_to_file(text=sentence, file_path=str(temp_path))
    return temp_path


if __name__ == "__main__":
    main()
