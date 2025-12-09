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
import contextlib
import os
import shutil
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from TTS.api import TTS
_WORD_RE = re.compile(r"[\w']+")
_PUNCT_TRANSLATION_TABLE = str.maketrans('', '', string.punctuation)

SENTINEL = "END"


@dataclass
class PracticeSentence:
    text: str
    audio_source: Path | None = None
    start: float | None = None
    end: float | None = None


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
        "--practice-audio",
        type=Path,
        help="Path to an existing audio file to transcribe for practice",
    )
    parser.add_argument(
        "--asr-model",
        default="base",
        help="Whisper model name for practice audio transcription (default: base)",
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

    text: str | None = None
    if args.text_file:
        text = args.text_file.read_text(encoding="utf-8").strip()
    elif args.text:
        text = args.text.strip()
    elif not args.practice_audio:
        text = _prompt_for_text()

    if not text and not args.practice_audio:
        raise SystemExit("No text or practice audio provided.")

    tts = TTS(model_name=args.model)

    output: Path | None = None
    if text:
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        with _suppress_output():
            tts.tts_to_file(text=text, file_path=str(output))
        print(f"Saved audio to {output}")

        if not args.no_play:
            _open_in_default_player(output)
            _maybe_replay(output)

    practice_sentences: list[PracticeSentence] = []
    practice_text: str | None = text
    if args.practice_audio:
        practice_audio_path = args.practice_audio.expanduser().resolve()
        practice_text, segments = _transcribe_audio_with_whisper(practice_audio_path, args.asr_model)
        practice_sentences.extend(_sentences_from_segments(segments, practice_audio_path))
    elif practice_text:
        practice_sentences.extend(_sentences_from_text(practice_text))

    if not args.no_quiz:
        if not practice_sentences:
            print("No text available for sentence practice; skipping quiz.")
            return
        practice_model_name = args.practice_model or args.model
        if practice_model_name == args.model:
            practice_tts = tts
        else:
            print(f"Loading practice model {practice_model_name} …")
            practice_tts = TTS(model_name=practice_model_name)

        _sentence_practice_session(practice_sentences, practice_tts, practice_model_name)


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


def _sentence_practice_session(sentences: list[PracticeSentence], tts: TTS, model_name: str) -> None:
    if not sentences:
        return

    print(
        f"\nSentence practice session ({len(sentences)} sentence"
        f"{'s' if len(sentences) != 1 else ''})."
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
                new_sentences = _sentences_from_text(new_text)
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
        source_label = "original audio" if sentence.audio_source else f"voice '{model_name}'"
        print(
            f"\nSentence {index + 1}/{len(sentences)} ready ({source_label}). "
            f"Listen carefully and transcribe what you hear."
        )
        temp_audio = _prepare_sentence_audio(sentence, tts)
        try:
            _open_in_default_player(temp_audio)
            while True:
                try:
                    action = input("(r)eplay, (p)ractice, (a)nswer, (n)ext, (q)uit: ").strip().lower()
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
                    accuracy, annotated = _compare_transcription(sentence.text, attempt)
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
                elif action in {"a", "answer"}:
                    print(f"Answer: {sentence.text}")
                elif action in {"n", "next", ""}:
                    index += 1
                    break
                elif action in {"q", "quit"}:
                    return
                else:
                    print("Options: r=replay, p=practice, a=answer, n=next, q=quit.")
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


def _sentences_from_text(text: str) -> list[PracticeSentence]:
    return [PracticeSentence(text=sentence) for sentence in _split_sentences(text)]


def _sentences_from_segments(segments: list[dict[str, Any]], audio_source: Path) -> list[PracticeSentence]:
    prepared: list[PracticeSentence] = []
    resolved = audio_source.expanduser().resolve()
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        try:
            start = float(segment.get("start", 0.0))
            end = float(segment.get("end", start))
        except (TypeError, ValueError):
            continue
        if end <= start:
            end = start + 0.01
        prepared.append(
            PracticeSentence(
                text=text,
                audio_source=resolved,
                start=max(0.0, start),
                end=end,
            )
        )
    return prepared


def _transcribe_audio_with_whisper(audio_path: Path, model_name: str) -> tuple[str, list[dict[str, Any]]]:
    try:
        import whisper  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SystemExit(
            "Whisper transcription requires the 'whisper' package. Install it with 'pip install -U openai-whisper'."
        ) from exc

    resolved = audio_path.expanduser().resolve()
    if not resolved.is_file():
        raise SystemExit(f"Practice audio file not found: {resolved}")

    print(f"Transcribing {resolved} with Whisper model '{model_name}' …")
    model = whisper.load_model(model_name)
    with _suppress_output():
        result = model.transcribe(str(resolved), verbose=False)
    text = result.get("text", "").strip()
    if not text:
        raise SystemExit("Whisper transcription produced no text.")

    sentence_count = len(_split_sentences(text))
    segments = result.get("segments") or []
    print(f"Transcription complete ({sentence_count} sentence{'s' if sentence_count != 1 else ''}).")
    return text, segments


def _synthesize_temp_audio(tts: TTS, sentence: str) -> Path:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        temp_path = Path(tmp.name)
    with _suppress_output():
        tts.tts_to_file(text=sentence, file_path=str(temp_path))
    return temp_path


def _prepare_sentence_audio(sentence: PracticeSentence, tts: TTS) -> Path:
    if sentence.audio_source and sentence.start is not None and sentence.end is not None:
        return _extract_audio_segment(sentence.audio_source, sentence.start, sentence.end)
    return _synthesize_temp_audio(tts, sentence.text)


def _extract_audio_segment(source: Path, start: float, end: float) -> Path:
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path is None:
        raise SystemExit("Cutting audio segments requires 'ffmpeg'. Please install it and rerun the command.")

    start = max(0.0, start)
    end = max(start + 0.01, end)
    with tempfile.NamedTemporaryFile(suffix=source.suffix or ".wav", delete=False) as tmp:
        target_path = Path(tmp.name)

    duration = max(0.01, end - start)
    cmd = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(source),
        "-t",
        f"{duration:.3f}",
        str(target_path),
    ]
    result = subprocess.run(cmd)
    if result.returncode != 0:
        target_path.unlink(missing_ok=True)
        raise SystemExit("Failed to extract audio segment with ffmpeg.")
    return target_path


@contextlib.contextmanager
def _suppress_output():
    with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull), contextlib.redirect_stderr(devnull):
        yield


if __name__ == "__main__":
    main()
