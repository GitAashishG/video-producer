"""Project spec (project.yaml): schema, validation, defaults."""
from __future__ import annotations
import yaml
from pathlib import Path
from .util import PRESET_DIR, VidError

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}

# High-level, editorial schema. Creative leaf nodes stay permissive on purpose;
# semantic checks below catch the things that actually break a render.
SCHEMA = {
    "type": "object",
    "required": ["project", "segments"],
    "properties": {
        "project": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "preset": {"type": "string"},
                "length": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                "lexicon": {"type": ["object", "string"]},
                "accent": {"type": ["string", "array"]},
                "name": {"type": "string"},
                "theme": {"type": "string"},
                "voice": {"type": "string"},
                "voice_style": {"type": "string"},
                "tts_speed": {"type": "number"},
                "tts_provider": {"type": "string", "enum": ["kokoro", "azure"]},
                "tts_region": {"type": "string"},
                "music": {"oneOf": [
                    {"type": "string", "enum": ["ambient", "none"]},
                    {"type": "object", "required": ["file"], "additionalProperties": False,
                     "properties": {
                         "file": {"type": "string"},
                         "bpm": {"type": "number", "exclusiveMinimum": 0},
                         "offset": {"type": "number"},
                         "start": {"type": "number", "minimum": 0},
                         "level": {"type": "number", "exclusiveMinimum": 0},
                         "duck_db": {"type": "number", "minimum": 0},
                         "snap": {"type": "string", "enum": ["beat", "bar", "off"]},
                         "tolerance": {"type": "number", "minimum": 0},
                         "end": {"type": "string", "enum": ["hit", "cut", "fade"]},
                     }}]},
                "captions": {"type": "boolean"},
                "caption_margin": {"type": "integer"},
                "sources_dir": {"type": "string"},
                "output": {
                    "type": "object",
                    "properties": {
                        "width": {"type": "integer"},
                        "height": {"type": "integer"},
                        "fps": {"type": "integer"},
                        "quality": {"type": "string", "enum": ["draft", "final"]},
                    },
                },
            },
        },
        "segments": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "kind"],
                "properties": {
                    "id": {"type": "string"},
                    "kind": {"type": "string", "enum": ["title", "footage"]},
                    "narration": {"type": "string"},
                    "style": {"type": "string"},
                    "styledegree": {"type": "number", "minimum": 0.01, "maximum": 2},
                    "snap": {"type": "string", "enum": ["beat", "bar", "off"]},
                    "music_off": {"type": "boolean"},
                    "audio": {"type": "string", "enum": ["tts", "source"]},
                    "duration": {"type": "number"},
                    "source": {"type": "string"},
                    "start": {},
                    "speed": {"type": "number", "exclusiveMinimum": 0},
                    "crop": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
                    "fin": {"type": "number"},
                    "fout": {"type": "number"},
                    "card": {"type": "object"},
                    "fx": {"type": "object"},
                    "lower_third": {"type": "object"},
                    "callouts": {"type": "array"},
                    "config_card": {"type": "object"},
                    "camera_tag": {"type": "object"},
                },
            },
        },
    },
}

DEFAULT_PROJECT = {
    "theme": "midnight",
    "voice": "am_michael",
    "tts_speed": 0.96,
    "tts_provider": "kokoro",
    "music": "ambient",
    "captions": True,
    "output": {"width": 1920, "height": 1080, "fps": 30, "quality": "final"},
}


def load_spec(path):
    path = Path(path)
    if not path.exists():
        raise VidError(f"spec not found: {path}")
    data = yaml.safe_load(path.read_text())
    _validate_schema(data)

    preset = (data.get("project") or {}).get("preset")
    proj = {**DEFAULT_PROJECT, **load_preset(preset), **(data.get("project") or {})} if preset \
        else {**DEFAULT_PROJECT, **(data.get("project") or {})}
    proj["output"] = {**DEFAULT_PROJECT["output"], **(proj.get("output") or {})}
    if not proj.get("sources_dir"):
        proj["sources_dir"] = str(path.parent)
    proj["lexicon"] = load_lexicon(proj.get("lexicon"), path.parent)
    data["project"] = proj

    errors = semantic_errors(data)
    if errors:
        raise VidError("spec validation failed:\n  - " + "\n  - ".join(errors))
    data["_spec_path"] = str(path)
    return data


def preset_names():
    return sorted(p.stem for p in PRESET_DIR.glob("*.yaml"))


def load_preset(name):
    """Project defaults for a video type (presets/<name>.yaml). Spec values override them."""
    p = PRESET_DIR / f"{name}.yaml"
    if not p.exists():
        raise VidError(f"unknown preset: {name} (have: {', '.join(preset_names())})")
    return dict(yaml.safe_load(p.read_text()).get("project") or {})


def load_lexicon(lex, base):
    """Pronunciation lexicon: {word: alias} or {word: {alias?, ipa?}}, inline or a YAML
    file path (relative to the spec). Returns {word: {"alias"?: str, "ipa"?: str}}."""
    if not lex:
        return {}
    if isinstance(lex, str):
        p = Path(lex).expanduser()
        p = p if p.is_absolute() else Path(base) / p
        if not p.exists():
            raise VidError(f"lexicon not found: {p}")
        lex = yaml.safe_load(p.read_text()) or {}
    out = {}
    for word, v in lex.items():
        entry = {"alias": v} if isinstance(v, str) else dict(v or {})
        if (not entry.get("alias") and not entry.get("ipa")) or set(entry) - {"alias", "ipa"}:
            raise VidError(f"lexicon entry {word!r}: give an alias string or {{alias, ipa}}")
        out[str(word)] = entry
    return out


def _validate_schema(data):
    try:
        import jsonschema
        jsonschema.validate(data, SCHEMA)
    except ImportError:
        if not isinstance(data, dict) or "project" not in data or "segments" not in data:
            raise VidError("invalid spec: must have 'project' and 'segments'")
    except Exception as e:  # jsonschema.ValidationError
        msg = getattr(e, "message", str(e))
        path = ".".join(str(p) for p in getattr(e, "absolute_path", []))
        raise VidError(f"spec schema error at '{path}': {msg}")


def semantic_errors(data):
    """Checks that prevent a broken render."""
    errs = []
    sources_dir = Path(data["project"]["sources_dir"])
    seen = set()
    for i, seg in enumerate(data["segments"]):
        sid = seg.get("id", f"#{i}")
        if sid in seen:
            errs.append(f"duplicate segment id: {sid}")
        seen.add(sid)
        if seg["kind"] == "footage":
            src = seg.get("source")
            if not src:
                errs.append(f"{sid}: footage segment needs 'source'")
            elif not (sources_dir / src).exists():
                errs.append(f"{sid}: source not found: {sources_dir / src}")
            if seg.get("start") is None and Path(src or "").suffix.lower() not in IMAGE_EXT:
                errs.append(f"{sid}: footage segment needs 'start' (stills don't)")
        else:  # title
            card = seg.get("card")
            if not card:
                errs.append(f"{sid}: title segment needs 'card'")
            elif card.get("style") == "plate":
                if not card.get("image"):
                    errs.append(f"{sid}: plate card needs 'image' (a still in sources_dir)")
                elif not (sources_dir / card["image"]).exists():
                    errs.append(f"{sid}: plate image not found: {sources_dir / card['image']}")
        if seg.get("audio") == "source":
            if seg["kind"] != "footage" or Path(seg.get("source") or "").suffix.lower() in IMAGE_EXT:
                errs.append(f"{sid}: audio: source needs video footage")
            if seg.get("narration"):
                errs.append(f"{sid}: audio: source keeps the footage's voice; drop 'narration' "
                            "(narrating over someone's recorded voice is a case-by-case call)")
            if seg.get("duration") is None:
                errs.append(f"{sid}: audio: source needs 'duration' (seconds of source to keep)")
            if float(seg.get("speed", 1.0)) != 1.0:
                errs.append(f"{sid}: audio: source plays at speed 1.0")
        elif not seg.get("narration") and seg.get("duration") is None:
            errs.append(f"{sid}: needs 'narration' or explicit 'duration'")
    music = data["project"].get("music")
    if isinstance(music, dict) and not (sources_dir / music["file"]).exists():
        errs.append(f"music file not found: {sources_dir / music['file']}")
    return errs
