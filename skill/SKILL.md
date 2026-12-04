---
name: video-producer
description: "Turn raw screen-recording / demo clips into a finished, narrated, captioned 1080p video using the durable `vid` toolkit (~/video-producer) instead of writing throwaway ffmpeg/Pillow/TTS scripts. USE THIS SKILL whenever the user says: 'make a demo video', 'create a tutorial video', 'turn these clips into a video', 'produce a video from folder X', 'make a video about Y', 'narrated demo', 'video from my recordings', or asks to edit/assemble/narrate/caption screen-recordings into a polished video. The toolkit owns ffmpeg/whisper/Kokoro-TTS/graphics; Copilot's job is to UNDERSTAND the footage and AUTHOR a high-level project.yaml spec, then render + verify + iterate."
---

# Video Producer

A durable pipeline lives at **`~/video-producer`** (a git repo) with
a CLI on PATH: **`vid`**.
Do NOT re-discover tooling or write one-off ffmpeg/Pillow/TTS scripts. Your role
is the **editor**: understand the footage, author a high-level `project.yaml`, then
`vid render` + `vid verify` + iterate. The toolkit owns all the mechanics.

Run `vid doctor` first if anything seems off. If `vid` is missing, run
`~/video-producer/install.sh`.

## Golden workflow

1. **Ingest** — note the source folder + the user's brief (goal, audience, tone,
   length, must-include, highlight timestamps). If unclear, make reasonable
   assumptions and state them.
2. **Probe**: `vid probe <file>` for each clip (duration, resolution, audio).
3. **Understand the footage** (this is where you add value):
   - `vid transcribe <file>` → what the presenter says (correct STT by context;
     the user may have an accent).
   - `vid contact <file> --start A --end B --every N [--crop x,y,w,h]` → an
     **accurately timestamped** contact sheet; `view` it to read the on-screen
     story and pin moments. (Contact timestamps are reliable — don't hand-seek.)
   - For event timing (a status flips, a value appears), prefer the tools over
     manual scrubbing: `vid find-event <file> --region x,y,w,h` (color-state
     transitions) or `vid ocr-find <file> --text "HUMAN" [--region ...]`.
     Results are advisory (carry confidence) — sanity-check against a frame.
4. **Author the spec** — write `<project>/project.yaml` (see reference.md). Keep
   it EDITORIAL (segments, source in-points, narration, callouts) — never raw
   ffmpeg. `vid validate project.yaml`.
5. **Draft render**: `vid render project.yaml --quality draft` (fast).
6. **Self-QA** (always, before claiming done):
   - `vid verify out/<name>.mp4 --expect-dur <D> --wh 1920x1080 --fps 30` → all
     checks must pass (decode, A/V, duration, loudness ≈-14 LUFS, true-peak).
   - Extract 4-6 frames at narration-critical times and `view` them: confirm
     each callout lands on the real on-screen event and nothing is clipped.
   - `vid phone-sheet out/<name>.mp4` and `view` it: captions and cards must read at
     390 px wide, where most people watch.
   - Before the first render, `vid lint project.yaml`: fix the phrasing it flags and
     check its length estimate against the target.
7. **Iterate** on the spec (timings, callouts, narration). Re-render is cheap:
   unchanged clips are cached; only edited segments rebuild.
8. **Final render**: `vid render project.yaml --quality final`, verify again.
9. Hand back the path. If the user wanted candidates, vary voice/pacing/theme and
   render a couple.

## Non-negotiable conventions
- **Clip length == its narration length** — the renderer enforces this so audio
  stays in sync automatically. Don't fight it; pick `start` so the key action
  lands under the matching narration line.
- **Draft first, final last.** Iterate in draft; only spend a final render once
  QA passes on the draft.
- **Verify before "done".** Never report success without `vid verify` passing AND
  a visual frame check. (This caught real loudness/peak bugs during development.)
- **Human-in-the-loop by default.** Produce a rough cut, surface it, take notes,
  then render final — unless the user asked for full-auto.
- **Pick `start` points using `vid contact`/`vid find-event`**, not guesses. The
  classic trap (`-ss T -i … fps=…`) mislabels timestamps; `vid contact` is accurate.

## Footage scope
v1 is tuned for **screencast / software demos** (the renderer does blurred-fill
scaling, lower-thirds, badges, config callouts, alert frames, Ken-Burns title
cards). Talking-head / b-roll work but have no special handling yet.

## When NOT to use
- Editing a single clip trivially (just call ffmpeg).
- Pure transcription with no video output (use `vid transcribe` directly).

See **reference.md** (same folder) for the full CLI, the spec schema, badge/anchor
names, theming, recipes, and troubleshooting.
