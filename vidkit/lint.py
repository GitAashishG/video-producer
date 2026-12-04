"""Script and layout lint for a project spec: AI-tell phrasing, names, phone-legibility
limits and a length estimate against the project's target range. Advisory, run before TTS."""
from __future__ import annotations
import re

# Measured on one 58-word technical script at speed 1.0 (2026-12-03).
PACE_WPM = {
    "en-US-Andrew:DragonHDLatestNeural": 155,
    "en-US-Ava:DragonHDLatestNeural": 147,
    "en-US-Emma:DragonHDLatestNeural": 148,
    "en-US-Brian:DragonHDLatestNeural": 131,
    "en-US-Harper:MAI-Voice-2.1-Flash": 166,   # joyful, while speaking (hype script, 2026-12-04)
    "af_heart": 144,
    "am_michael": 132,
}
DEFAULT_WPM = 145
PAD_S = 0.85            # lead + tail silence tts.synth adds to every narrated segment
MIN_CAPTION_PX = 54     # readable at 390 px wide
MAX_CARD_ROWS = 4
MAX_CALLOUTS = 2

_AI_WORDS = ("additionally crucial delve delves delving enduring enhance enhances fostering foster "
             "garner interplay intricate landscape pivotal showcase showcases showcasing tapestry "
             "testament underscore underscores vibrant leverage leverages leveraging utilize utilizes "
             "facilitate facilitates numerous seamless seamlessly groundbreaking revolutionary "
             "cutting-edge game-changer").split()

# (rule, regex, message, spoken_only)
RULES = [
    ("contrast", re.compile(r",\s*not\s+\w", re.I), "contrast framing (\"X, not Y\"); state the point", False),
    ("not-just", re.compile(r"\bnot (?:just|only|merely)\b", re.I), "\"not just X, but Y\"", False),
    ("dash", re.compile(r"[\u2014\u2013]|\s--?\s"), "dash as punctuation; use a period or comma", False),
    ("colon", re.compile(r":\s+\S"), "mid-sentence colon in narration", True),
    ("ai-word", re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, _AI_WORDS)) + r")(?![\w-])", re.I),
     "AI-tell vocabulary; use the plain word", False),
    ("is-verb", re.compile(r"\b(?:serves as|stands as|boasts)\b", re.I), "fancy \"is\"", False),
    ("filler", re.compile(r"\b(?:in order to|it is important to note|due to the fact)\b", re.I), "filler phrase", False),
    ("name", re.compile(r"\bAshish\b"), "spell it Aashish (double A)", False),
]


def _texts(seg):
    """(field, text, spoken) for everything a viewer hears or reads in a segment."""
    if seg.get("narration"):
        yield "narration", seg["narration"], True
    card = seg.get("card") or {}
    for k in ("kicker", "title", "subtitle"):
        if card.get(k):
            yield f"card.{k}", str(card[k]), False
    for i, chip in enumerate(card.get("chips") or []):
        yield f"card.chips[{i}]", str(chip), False
    lt = seg.get("lower_third") or {}
    for k in ("kicker", "title"):
        if lt.get(k):
            yield f"lower_third.{k}", str(lt[k]), False
    for i, co in enumerate(seg.get("callouts") or []):
        for k in ("text", "sub"):
            if co.get(k):
                yield f"callouts[{i}].{k}", str(co[k]), False
    cc = seg.get("config_card") or {}
    for k in ("kicker", "title"):
        if cc.get(k):
            yield f"config_card.{k}", str(cc[k]), False
    for i, row in enumerate(cc.get("rows") or []):
        for j, cell in enumerate(row[:2]):
            yield f"config_card.rows[{i}][{j}]", str(cell), False
    if (seg.get("camera_tag") or {}).get("text"):
        yield "camera_tag.text", str(seg["camera_tag"]["text"]), False


def lint(spec, theme=None):
    proj = spec["project"]
    issues = []

    def add(sid, field, rule, msg, text=""):
        issues.append({"segment": sid, "field": field, "rule": rule, "message": msg, "text": text})

    words, seconds = 0, 0.0
    wpm = round(PACE_WPM.get(proj.get("voice"), DEFAULT_WPM) * float(proj.get("tts_speed", 1.0)))
    for seg in spec["segments"]:
        sid = seg["id"]
        for field, text, spoken in _texts(seg):
            for rule, rx, msg, spoken_only in RULES:
                if spoken_only and not spoken:
                    continue
                for m in rx.finditer(text):
                    a, b = max(0, m.start() - 30), min(len(text), m.end() + 30)
                    add(sid, field, rule, msg, text[a:b].strip())
        rows = len((seg.get("config_card") or {}).get("rows") or [])
        if rows > MAX_CARD_ROWS:
            add(sid, "config_card.rows", "card-rows", f"{rows} rows; keep cards to {MAX_CARD_ROWS} for phone viewing")
        n = len(seg.get("callouts") or [])
        if n > MAX_CALLOUTS:
            add(sid, "callouts", "callouts", f"{n} callouts; keep to {MAX_CALLOUTS} on screen")
        if seg.get("narration"):
            w = len(seg["narration"].split())
            words += w
            seconds += max(w / wpm * 60 + PAD_S, float(seg.get("duration") or 0))
        else:
            seconds += float(seg.get("duration") or 5.0)

    if theme is not None and int(theme.captions.get("size", 0)) < MIN_CAPTION_PX:
        add("-", "theme.captions.size", "caption-size",
            f"captions at {theme.captions['size']} px; use at least {MIN_CAPTION_PX} for phone viewing")

    est = {"words": words, "wpm": wpm, "seconds": round(seconds, 1)}
    length = proj.get("length")
    if length:
        lo, hi = length
        est["target"] = [lo, hi]
        if seconds > hi:
            add("-", "project.length", "length",
                f"estimated {seconds:.0f} s is over the {hi:.0f} s maximum; cut about "
                f"{(seconds - hi) * wpm / 60:.0f} words")
        elif seconds < lo:
            add("-", "project.length", "length", f"estimated {seconds:.0f} s is under the {lo:.0f} s minimum")
    return {"ok": not issues, "issues": issues, "estimate": est}
