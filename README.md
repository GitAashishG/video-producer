# video-producer

A durable, quality-biased pipeline that turns raw screen-recording / demo clips
into a finished, narrated, captioned 1080p video — driven by a high-level
`project.yaml` spec so you never hand-write ffmpeg/Pillow/TTS scripts again.

The creative work (story, pacing, callouts) is authored in the spec (by you or by
Copilot via the **video-producer** skill). The deterministic toolkit (`vid`) owns
all the mechanics: scaling, overlays, neural TTS, original music + ducking,
loudness normalization, captions, and verification.

> Lives at `~/video-producer`. `venv/`, `models/`, and all clips/renders are
> gitignored — clone is code-only; `install.sh` rebuilds the rest.

## Requirements
- **macOS** (via [Homebrew](https://brew.sh)) **or Linux** (Debian/Ubuntu `apt`,
  Fedora `dnf`, Arch `pacman`). `install.sh` detects the OS and installs `ffmpeg`,
  `espeak-ng`, `tesseract`, and `libsndfile`. On Linux it also builds `whisper.cpp`
  from source (no distro package); macOS gets it from the `whisper-cpp` formula.
- **Python ≥ 3.11** — `install.sh` auto-picks the newest it finds (3.13 → 3.12 → 3.11).
- **`~/.local/bin` on your `PATH`** (where `vid` / `whisper-cli` are linked). If it isn't:
  ```bash
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc && exec zsh   # bash: ~/.bashrc
  ```
- **Fonts are bundled** (`assets/fonts/` — Inter + JetBrains Mono, OFL). No system
  fonts required; output is byte-identical across machines and OSes.

## Install / repair
```bash
git clone https://github.com/GitAashishG/video-producer.git ~/video-producer
~/video-producer/install.sh         # idempotent: brew tools, venv, models, links `vid`, installs skill
vid doctor                          # health check
```
> Prefer SSH? `git clone git@github.com:GitAashishG/video-producer.git ~/video-producer`.

## Quickstart
```bash
mkdir -p ~/video-producer/projects/mydemo && cd $_
# 1. inspect footage
vid probe /path/clip.mp4
vid contact /path/clip.mp4 --start 0 --end 60 --every 4   # then open the PNG
# 2. write project.yaml  (schema + recipes: skill/reference.md)
vid validate project.yaml
# 3. iterate fast, then finalize
vid render  project.yaml --quality draft
vid verify  out/mydemo.mp4 --expect-dur 110 --wh 1920x1080 --fps 30
vid render  project.yaml --quality final
```

## What's in the box
- **Neural narration**: Kokoro (local) or Azure Speech (`tts_provider: azure`, key from `$AZURE_SPEECH_KEY`), incremental TTS cache, swappable voices, and per-line voice styles (`style: excited`) on Azure voices that have them.
- **Music**: a track of your own (`music: {file: …}`), ducked under the voice, with segment cuts snapped to its beats or bars, drop-outs per segment and an ending on a hit; or an original ambient bed synthesized per length.
- **Graphics**: themed title/part/outro cards, full-bleed title plates (1-2 words over a still),
  Ken Burns push-ins on stills, a "Generated" tag for AI imagery, lower-thirds, safety/info badges,
  config callout cards, alert frames — all PNG overlays (Pillow, not ffmpeg
  drawtext), so typography is crisp and fully styleable via `themes/`.
- **Assisted event detection** (`vid find-event`, `vid ocr-find`) to pin on-screen
  moments instead of scrubbing by hand. Advisory + manual override.
- **Verification contract** (`vid verify`): decode integrity, A/V presence,
  duration vs spec, loudness (~-14 LUFS), true-peak guard.
- **Presets per video type** (`project.preset`, `vid presets`): product demo, technical
  briefing, handoff, daily status and evidence clip, each with its voice, music, captions,
  accent colour and target length.
- **Script lint** (`vid lint`): AI-tell phrasing, name spelling, phone-legibility limits
  and a length estimate, before any TTS is spent.
- **Pronunciation lexicon** (`project.lexicon`): aliases or IPA per word.
- **Presenter audio** (`audio: source`): keep a recorded voice on a segment instead of TTS,
  captioned from a Whisper transcript you can correct.
- **Captions** broken at phrase boundaries, burned in and as a WebVTT sidecar;
  `vid phone-sheet` shows them at phone width.
- **Clip cache**: edit one segment, only that clip re-renders.

## Layout
```
bin/vid  install.sh  vidkit/  themes/  presets/  assets/fonts/  skill/  models/  venv/  projects/<name>/
```
`projects/<name>/` holds `project.yaml`, `.vidbuild/` (intermediates), `out/<name>.mp4`.

## Copilot
The **video-producer** skill ships in [`skill/`](skill/); `install.sh` copies it to
`~/.copilot/skills/video-producer/` so Copilot can drive this end-to-end — just say
*"make a demo/tutorial video about Y from folder Z"*. Full CLI + spec reference
(in-repo): [`skill/reference.md`](skill/reference.md).

## Cross-platform
macOS and Linux are supported from the same `install.sh`. To validate Linux
support from any machine (incl. a Mac), build the bundled image — it runs the
installer and a title-only smoke render/verify; a green build means Linux works:
```bash
docker build -t video-producer-linux .
```
Windows isn't targeted directly — use WSL2 (Ubuntu), where the Linux path applies.

## Roadmap (deferred)
Voice cloning · per-interval VLM captioning · talking-head/b-roll modes ·
multi-candidate batches · web UI for brief intake + timestamped review notes.

## License
MIT — see [`LICENSE`](LICENSE). Bundled fonts (Inter, JetBrains Mono) are under the
SIL Open Font License; see `assets/fonts/LICENSE-*.txt`.
