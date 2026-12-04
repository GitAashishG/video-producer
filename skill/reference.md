# Video Producer — Spec Reference

Full CLI + `project.yaml` reference for authoring videos with `vid`. For install
and the quickstart, see the top-level [README](../README.md).

## Layout
```
video-producer/                (default clone: ~/video-producer)
├── bin/vid                  CLI (symlinked to ~/.local/bin/vid)
├── install.sh               idempotent installer
├── vidkit/                  python package (util, theme, spec, gfx, tts,
│                            transcribe, probe, contact, audio, render,
│                            events, verify, doctor, lint, cli)
├── themes/midnight.yaml     default theme (palette, fonts, badges, captions)
├── presets/                 one project-defaults file per video type (vid presets)
├── assets/fonts/            bundled Inter + JetBrains Mono (OFL) — no system fonts
├── skill/                   Copilot skill (SKILL.md + this reference.md)
├── models/                  whisper ggml + kokoro onnx/voices (gitignored)
├── venv/                    python ≥3.11 env (kokoro, soundfile, Pillow, …)
└── projects/<name>/         project.yaml + .vidbuild/ (artifacts) + out/<name>.mp4
```
Env: `VIDEO_PRODUCER_HOME` auto-resolves from the repo location. The `vid` wrapper
sets `PYTHONPATH` and uses the venv python.

## CLI

| Command | Purpose |
|---|---|
| `vid doctor` | Environment health check (tools, models, fonts, ffmpeg features). |
| `vid probe FILE` | JSON metadata (duration, streams, resolution, fps, aspect). |
| `vid contact FILE [--start S --end E --every N --cols C --crop x,y,w,h --out P]` | Accurately-timestamped, PIL-labeled contact sheet. **Use to pin events.** |
| `vid phone-sheet FILE [--at t1,t2,… \| --n N] [--width 390 --cols 3 --out P]` | Frames scaled to a phone held upright (390 px wide) for legibility QA: can you read the captions and cards? |
| `vid transcribe FILE [--model M --out J]` | Whisper transcript (segments). Defaults to **large-v3-turbo** when present (quality), else small.en. Authoring aid — not used at render time. |
| `vid find-event FILE --region x,y,w,h [--start --end --fps]` | Color-state transitions (alert/ok) with confidence. Advisory. |
| `vid ocr-find FILE --text STR [--region x,y,w,h --start --end]` | Time ranges where text appears on screen (tesseract). Advisory. |
| `vid validate SPEC` | Validate a project.yaml (schema + semantics). |
| `vid lint SPEC` | Advisory script and layout lint: AI-tell phrasing ("X, not Y", dashes, mid-sentence colons, AI vocabulary), name spelling, cards over 4 rows, more than 2 callouts, captions under 54 px, and a length estimate from the voice's pace against `project.length`. JSON out; exit 1 on findings. Run it before the first render. |
| `vid render SPEC [--quality draft\|final]` | Build the video → `out/<name>.mp4` plus a WebVTT sidecar `out/<name>.vtt` (same cues as the burned captions). |
| `vid verify FILE [--expect-dur D --wh WxH --fps F]` | Quality contract (decode, A/V, duration, LUFS, true-peak). Exit 2 on fail. |
| `vid themes` | List themes. |
| `vid presets` | List presets (one per video type). |
| `vid install COMP [--force]` | Fetch optional models: `whisper-large`, `whisper-small`, `kokoro`, `voices`. |

`--crop` / `--region` are **fractions** of width/height: `x,y,w,h` (origin
top-left). Example right panel below the button row: `0.62,0.16,0.20,0.24`.

## Locating on-screen moments (narrated vs un-narrated source)

`start` / `at` / `until` can be a literal time **or** a named `event:`. Two ways to
find those times:

- **Narrated source** → `vid transcribe clip.mp4 --out t.json` gives you per-line
  `{start, end, text}`. Use the timestamps as `start:` splice points and rewrite the
  text into clean `narration:` lines.
- **Un-narrated source** → pin moments by what's on screen:
  - `vid ocr-find clip.mp4 --text "Settings" --region 0.6,0,0.4,0.35` → time ranges
    where that text appears.
  - `vid find-event clip.mp4 --region 0.62,0.16,0.20,0.24` → visual state transitions.
  - `vid contact clip.mp4 --start 44 --end 62 --every 2` → eyeball a labeled sheet.

Record the chosen time as an `event:` (below) and reference it with `start: event:NAME`.

> **Audio:** by default every segment is **TTS narration** (plus music where the project
> has it) and the source clip's own audio is dropped. To keep a presenter's recorded voice,
> set `audio: source` on the segment (below): its sound is kept and captioned from a transcript.

## project.yaml schema

```yaml
project:
  name: my-demo                 # output filename stem
  preset: handoff               # presets/<name>.yaml: voice, TTS, music, captions, length for a video type.
                                #   product-demo | technical-briefing | handoff | daily-status | evidence-clip | launch-reel.
                                #   Anything set here in project: overrides the preset.
  length: [60, 150]             # target seconds; vid lint estimates the length and warns outside it
  lexicon: lexicon.yaml         # pronunciation: inline {word: alias} or {word: {alias, ipa}}, or a YAML path
                                #   (relative to this file). Azure: <sub alias> or <phoneme ipa>;
                                #   Kokoro: the alias only. Captions keep the written word.
  accent: accent2               # recolour the theme's accent: a palette key (accent2, ok, warn, …) or [r, g, b]
  theme: midnight               # themes/<name>.yaml
  voice: am_michael             # Kokoro voice (af_heart, am_adam, bm_george, …) or Azure voice name
  voice_style: joyful           # Azure voices with styles (MAI, some neural): mstts:express-as for every line;
                                #   override per segment with style / styledegree
  tts_speed: 0.96               # Azure: mapped to SSML prosody rate (1.0 = none)
  tts_provider: kokoro          # kokoro (local) | azure (Azure Speech REST)
  tts_region: eastus2           # azure only; or AZURE_SPEECH_REGION
  # azure reads the key ONLY from $AZURE_SPEECH_KEY, never from the spec:
  #   export AZURE_SPEECH_KEY=$(az cognitiveservices account keys list -n <res> -g <rg> --query key1 -o tsv)
  # billed characters accumulate in .vidbuild/audio/tts_usage.json
  music: ambient                # ambient | none | a track (below)
  # music:                      # a real music bed: ducked under the voice, cut points snapped to its beat
  #   file: music/track.mp3     # relative to sources_dir; any format ffmpeg reads
  #   bpm: 128                  # optional: skips tempo detection (detected to ~0.02 BPM otherwise)
  #   offset: 0.21              # optional: first beat in seconds (detected otherwise)
  #   start: 0                  # seconds into the track where the video starts
  #   level: 0.4                # bed gain
  #   duck_db: 8                # attenuation under speech (6-9 keeps the pulse)
  #   snap: beat                # beat | bar | off: move segment boundaries onto the grid (per segment too)
  #   tolerance: 0.25           # seconds a boundary may move later when snapping to a beat
  #   end: hit                  # hit: rings one beat into the last segment, then silence | cut | fade
  captions: false               # burn PNG captions on footage w/o a lower_third
  caption_margin: 64            # px from the bottom; raise (e.g. 150) to clear a UI timeline in the footage; also per segment
  sources_dir: /abs/path        # default: the project.yaml's folder
  output: {width: 1920, height: 1080, fps: 30, quality: final}

segments:
  # ---- title card ----
  - id: intro
    kind: title
    card:
      style: hero               # hero | part | outro | plate
      kicker: "PRODUCT NAME"
      title: "THE HEADLINE"
      subtitle: "one-line value prop"
      # part style: add  part: "02"
      # outro style: add chips: ["a","b","c"]
      # plate style: a full-bleed still with a slow push-in and 1-2 words over it:
      #   image: plates/sky.png (sources_dir), size: 10 (% of frame height), y: 0.5,
      #   tone: light | dark, weight: regular, dim: 0.12 (darken), zoom: 0.06, text_in: 0 (s)
      accent: accent            # accent | accent2 (palette key)
    narration: "Spoken line. Segment duration = this line's length."
    style: excited              # optional voice style for this line (and styledegree: 0.01-2)

  # ---- footage ----
  - id: step1
    kind: footage
    source: clip.mp4            # relative to sources_dir; .png/.jpg/.webp = still held for the narration
    start: 49                   # seconds | "mm:ss.s" | "event:NAME" (not needed for stills)
    audio: tts                  # tts (default) | source: keep this clip's own sound (a presenter's voice)
                                #   instead of narration. Needs `duration`, speed 1.0, no `narration`.
                                #   Captions come from a Whisper transcript in .vidbuild/transcripts/<id>.json;
                                #   fix its text by hand and re-render (edits stick until source/start/duration change).
    speed: 1.0                  # >1 fast-forwards: plays duration*speed s of source
    crop: [0, 0.2, 1, 0.55]     # optional [x, y, w, h] fractions: frame a region (e.g. part of a phone screenshot)
    fin: 0.0                    # fade-in from black (cards default to theme dip)
    fout: 0.0                   # fade-out to black
    fx:
      vignette: true
      scrim: true               # auto-on when lower_third present
      alert_frame: {color: danger, at: 3.2, until: 9.9}
      kenburns: {zoom: 0.06}    # stills only: slow push-in over the segment
      generated: true           # small "Generated" tag top right (or a string for other text)
    snap: beat                  # beat | bar | off: this segment's end on the music grid (default: project music.snap;
                                #   off for audio: source). bar holds to the next downbeat.
    music_off: true             # drop the music bed under this segment; it comes back on the grid
    lower_third: {kicker: "LABEL", title: "Line one|Line two", at: 0.8, until: 8, accent: accent}
    camera_tag: {badge: info, text: "LIVE CAMERA", anchor: abovecam, at: 9.5}
    callouts:
      - {badge: info, text: "STEP 2 OF 5", sub: "optional sub", anchor: top-center, at: 3.2, until: 9.9}
      - {badge: ok,   text: "DONE", anchor: below-prev, at: 6.8}
    config_card: {kicker: "SETTINGS", title: "Configurable", anchor: center-right, at: 1.4, width: 760,
                  rows: [["Format","1080p","accent2"], ["FPS","30","ink"]]}
    narration: "Spoken line for this footage segment."
```

Duration: auto from `narration` (TTS length). For a title with no narration, set
`duration: 5`. The renderer keeps **clip length == narration length** for sync.

### Badges (theme `midnight`)
`clear` (green dot) · `human` (red, big, warn icon) · `stop` (red square) ·
`resume` (green triangle) · `info` (cyan dot) · `warn` (amber) · `ok` (green dot).
Each callout = `{badge, text, sub?, anchor, at, until?}`.

### Anchors
`top-left/tl`, `top-center/tc`, `top-right/tr`, `center-left/cl`, `center`,
`center-right/cr`, `bottom-left/bl`, `bottom-right/br`, `below-prev` (under the
previous badge, aligned to its side: left, centre or right), `abovecam` (above a bottom-right webcam).
Overlays fade out so they're gone at `until`; back-to-back captions never overlap.

### Card styles
`hero` (shield + kicker + big title + subtitle), `part` (PART NN + title + sub),
`outro` (shield + title + chips + subtitle), `plate` (full-bleed still + 1-2 words; no captions).

### Event references
Anchor any `start`/`at`/`until` to a named event: `start: "event:step1"`.
Provide events either in the spec:
```yaml
events: {step1: 52.0, done: 60.0}
```
or in `<project>/.vidbuild/events.json` (e.g. seeded from `vid find-event`).

## Recipes

- **Pin a moment**: `vid contact clip.mp4 --start 44 --end 62 --every 2 --crop 0.6,0.0,0.4,0.35` then `view` the sheet; or `vid ocr-find clip.mp4 --text "Settings"`.
- **Change the narrator**: set `project.voice` (e.g. `af_heart`) and re-render. With a preset, the preset's voice is the default.
- **Fix a pronunciation**: add the word to `project.lexicon` (e.g. `Aashish: {ipa: "ˈɑːʃiːʃ"}` or `ROS: "R O S"`); only segments that use it re-synthesize.
- **Keep a presenter's voice**: footage segments with `audio: source` and `duration: N` keep N seconds of the clip's own sound, captioned from its transcript. Correct names in `.vidbuild/transcripts/<id>.json` and re-render.
- **Check phone legibility**: `vid phone-sheet out/<name>.mp4` and read the sheet; captions should be readable at that size.
- **Candidates**: copy project.yaml → project-b.yaml, change voice/theme/pacing, render both.
- **Add captions**: `project.captions: true` (applies to footage segments without a lower_third).
- **Cut to music**: set `project.music` to a track; boundaries snap to its beats (narrated segments may end up
  to 0.4 s early, inside their trailing silence, so no word is cut). `.vidbuild/snap.json` lists every boundary
  and how far it moved; the render log names any it couldn't snap. Set `snap: bar` on structural cuts.
- **Hook plates**: title segments with `card: {style: plate, image, title}` and `duration` of two beats each.
- **New theme**: copy `themes/midnight.yaml`, tweak palette/fonts, set `project.theme`.

## Gotchas / why things are the way they are
- **Text is always PNG overlays** (Pillow), captions as PNG strips — the renderer
  never relies on ffmpeg `drawtext`/`libass`, so output is identical on macOS and
  Linux. `vid doctor` reports which ffmpeg text features exist (informational only).
- **Fonts are bundled** (`assets/fonts/`, Inter + JetBrains Mono, OFL) and referenced
  by repo-relative path in `themes/midnight.yaml`; non-absolute paths resolve against
  `VIDEO_PRODUCER_HOME`. Deterministic output across machines — no system fonts.
- **Loudness is auto-normalized** at mux (two-pass loudnorm → ~-14 LUFS, true peak
  ≤ -1 dBFS via a no-autolevel limiter). `vid verify` enforces it.
- **Accurate seeking**: `vid contact` uses output-seek per frame, so tile
  timestamps are correct. Avoid `ffmpeg -ss T -i … fps=…` for timing (it mislabels).
- **Clip cache**: clips are keyed by (segment + duration + output + encoder settings +
  theme contents + the renderer/gfx code + source mtime). Editing one segment re-renders
  only that clip; changing the theme or vidkit re-renders all. TTS is cached by text,
  voice, speed and the lexicon entries the text uses.
- **Unsupported glyphs auto-fallback**: the theme font lacks some symbols (e.g. `→`),
  so gfx maps them to renderable equivalents (`→`→`>`, `•`→`·`). Prefer `·`/`>`
  in callout text; arrows won't tofu.
- **Long-video seeks are fast**: `vid contact` uses hybrid fast+accurate seek, so
  it stays quick even on 10-min 4K sources.
- **Draft vs final**: draft = veryfast/CRF26 (iterate), final = medium/CRF18 capped at
  6 Mbit/s for 1080p (scaled by frame area), so busy footage stays a deliverable size.

## Extending
- Add a CLI subcommand: edit `vidkit/cli.py` (argparse) + a function in the
  matching module.
- Add a footage "mode" later: branch in `render._build_clip` on a `seg.mode`.
- Deferred (not yet built): voice cloning, per-interval VLM captioning, web UI,
  multi-candidate batch, talking-head compositing.
