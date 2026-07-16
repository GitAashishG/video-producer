"""Theme loading: palette, fonts, badge + caption styling."""
from __future__ import annotations
import yaml
from pathlib import Path
from .util import THEMES, HOME, rgba, VidError

_FONT_CACHE = {}


class Theme:
    def __init__(self, data: dict):
        self.data = data
        self.palette = data["palette"]
        self.fonts_cfg = data["fonts"]

    @classmethod
    def load(cls, name_or_path):
        p = Path(name_or_path)
        if not p.exists():
            p = THEMES / f"{name_or_path}.yaml"
        if not p.exists():
            raise VidError(f"theme not found: {name_or_path}")
        return cls(yaml.safe_load(p.read_text()))

    # ---- colors ----
    def color(self, name, alpha=255):
        if name not in self.palette:
            raise VidError(f"unknown palette color: {name}")
        return rgba(self.palette[name], alpha)

    # ---- fonts ----
    def font(self, role, size):
        from PIL import ImageFont
        cfg = self.fonts_cfg.get(role) or self.fonts_cfg["regular"]
        path = Path(cfg["path"])
        if not path.is_absolute():
            path = HOME / path          # bundled fonts are repo-relative
        key = (str(path), cfg.get("index", 0), size)
        if key not in _FONT_CACHE:
            _FONT_CACHE[key] = ImageFont.truetype(str(path), size, index=cfg.get("index", 0))
        return _FONT_CACHE[key]

    # ---- sub-configs ----
    def badge(self, name):
        b = dict(self.data.get("badges", {}).get(name, {}))
        b.setdefault("icon", "dot")
        b.setdefault("color", "accent2")
        b.setdefault("big", False)
        return b

    @property
    def captions(self):
        c = dict(self.data.get("captions", {}))
        c.setdefault("font", "medium"); c.setdefault("size", 44)
        c.setdefault("position", "bottom")
        return c

    @property
    def music(self):
        m = dict(self.data.get("music", {}))
        m.setdefault("base_level", 0.42); m.setdefault("duck_db", 13)
        return m

    @property
    def dip(self):
        return float(self.data.get("transitions", {}).get("dip_to_black", 0.4))
