# Text to Speech Playground

Coqui TTS lets you turn text into natural speech locally. This repo gives you two thin wrappers around it:

- `simple_tts.py` — command-line helper that reads a `.txt` file and saves a `.wav`.
- `gui_tts.py` — minimalist Tkinter UI (requires macOS 13+; see note below).
- `web_tts.py` — Gradio web UI that runs in your browser (works even when Tkinter is unavailable).

## Setup

```bash
PYENV_VERSION=3.10.13 python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install coqui-tts
pip install soundfile
```

If you are reusing the project later, only the `source .venv/bin/activate` step is needed.

## CLI usage

```bash
# fully interactive – run it, type/paste paragraphs, then finish with a line containing only END
python simple_tts.py

# from a text file
python simple_tts.py input.txt -o output.wav

# inline text (no file needed)
python simple_tts.py -t "你好，欢迎使用 Coqui 文字转语音。" -o inline.wav

# or switch to a different pretrained voice / language:
python simple_tts.py input.txt -o my.wav --model tts_models/zh-CN/baker/tacotron2-DDC

# use a different voice just for sentence practice
python simple_tts.py --practice-model tts_models/en/vctk/vits

# skip auto-play once saved
python simple_tts.py -t "..." --no-play

# skip the transcription quiz prompt
python simple_tts.py --no-quiz
```

> While in interactive mode, you can paste multiple paragraphs (blank lines are preserved). When you're done, type `END` on its own line and press Enter.

By default, the generated WAV opens in your system's default player (`open` on macOS, `xdg-open` on Linux, `Start-Process` on Windows). After it launches you'll be asked if you want to replay it; answering `y`/`yes` keeps reopening the audio until you reply with anything else. Use `--no-play` if you prefer to skip all of this and launch the file yourself.

When playback finishes, the script splits the original text into sentences and walks through them one at a time. You can pick a separate voice for this phase via `--practice-model` (otherwise it reuses the main `--model`). For each sentence it plays a short clip and waits for you to choose:

- `r` — replay that sentence
- `p` — practice typing what you heard (finish with `END`); you'll get an accuracy percentage plus annotations:
- matching words stay as-is
- missing reference words show up as `___`
- any wrong/extra typed word shows as `typed(x)`
- `n` (or just Enter) — move to the next sentence
- `q` — quit the session

Pass `--no-quiz` if you want to skip the sentence-by-sentence practice entirely.

## GUI usage (Tkinter)

```bash
python gui_tts.py
```

Type text into the window, optionally pick a destination file, and click **Generate Speech**. The first synthesis run downloads the pretrained model, so it may take a minute; subsequent generations are instant.

> **Heads-up:** Tkinter relies on the system Tcl/Tk libraries. On some macOS + Python (pyenv) combinations you may see `macOS 26 (2601) or later required`. If that happens, use the web UI below (or rebuild Python against an up-to-date Tcl/Tk).

## Web UI (browser-based)

```bash
pip install gradio  # once
python web_tts.py
```

Open the local link Gradio prints (usually http://127.0.0.1:7860), type your text, pick a voice, and press **Generate**. The audio player will let you preview and download the WAV immediately.
