"""Media probe summary."""
from __future__ import annotations
from .util import ffprobe_json


def probe(path):
    info = ffprobe_json(path)
    out = {"path": str(path), "duration": float(info["format"].get("duration", 0)),
           "size": int(info["format"].get("size", 0)),
           "bit_rate": int(info["format"].get("bit_rate", 0) or 0), "streams": []}
    for s in info["streams"]:
        st = {"type": s.get("codec_type"), "codec": s.get("codec_name")}
        if s.get("codec_type") == "video":
            st.update(width=s.get("width"), height=s.get("height"),
                      fps=_fps(s.get("r_frame_rate", "0/1")),
                      aspect=round((s.get("width", 0) / s.get("height", 1)), 4) if s.get("height") else None)
        elif s.get("codec_type") == "audio":
            st.update(sample_rate=s.get("sample_rate"), channels=s.get("channels"))
        out["streams"].append(st)
    v = next((s for s in out["streams"] if s["type"] == "video"), None)
    out["video"] = v
    return out


def _fps(r):
    try:
        n, d = r.split("/")
        return round(float(n) / float(d), 3) if float(d) else 0.0
    except Exception:
        return 0.0
