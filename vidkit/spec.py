"""Project spec (project.yaml): schema, validation, defaults."""
from __future__ import annotations
import yaml
from pathlib import Path
from .util import VidError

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
                "name": {"type": "string"},
                "theme": {"type": "string"},
                "voice": {"type": "string"},
                "tts_speed": {"type": "number"},
                "tts_provider": {"type": "string", "enum": ["kokoro", "azure"]},
                "tts_region": {"type": "string"},
                "music": {"type": "string", "enum": ["ambient", "none"]},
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

    proj = {**DEFAULT_PROJECT, **(data.get("project") or {})}
    proj["output"] = {**DEFAULT_PROJECT["output"], **(proj.get("output") or {})}
    if not proj.get("sources_dir"):
        proj["sources_dir"] = str(path.parent)
    data["project"] = proj

    errors = semantic_errors(data)
    if errors:
        raise VidError("spec validation failed:\n  - " + "\n  - ".join(errors))
    data["_spec_path"] = str(path)
    return data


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
            if not seg.get("card"):
                errs.append(f"{sid}: title segment needs 'card'")
        if not seg.get("narration") and seg.get("duration") is None:
            errs.append(f"{sid}: needs 'narration' or explicit 'duration'")
    return errs
