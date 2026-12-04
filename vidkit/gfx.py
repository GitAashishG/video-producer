"""Theme-driven graphics generation (transparent PNG overlays + full-frame cards)."""
from __future__ import annotations
from PIL import Image, ImageDraw, ImageFilter
from .util import rgba


class Gfx:
    def __init__(self, theme, W=1920, H=1080):
        self.t = theme
        self.W, self.H = W, H

    # ---------- low-level ----------
    def _c(self, name, a=255):
        return self.t.color(name, a)

    def _f(self, role, size):
        return self.t.font(role, size)

    # Glyphs some theme fonts lack -> renderable fallbacks (prevents tofu boxes).
    GLYPH_FALLBACK = {"→": ">", "⟶": ">", "⇒": ">", "➜": ">", "➔": ">", "▶": ">",
                      "←": "<", "↦": ">", "•": "·", "✓": "", "✗": "x"}

    def _safe(self, s):
        s = str(s)
        for bad, good in self.GLYPH_FALLBACK.items():
            if bad in s:
                s = s.replace(bad, good)
        return s

    def _tw(self, d, s, f):
        b = d.textbbox((0, 0), self._safe(s), font=f)
        return b[2] - b[0], b[3] - b[1]

    def _fit(self, d, s, role, size, maxw=None, floor=0.5):
        """Largest font of `role` up to `size` whose rendering of `s` fits `maxw`
        (default: frame width minus margins); never below floor*size."""
        maxw = maxw or self.W - 200
        lowest = int(size * floor)
        f = self._f(role, size)
        while size - 4 >= lowest and self._tw(d, s, f)[0] > maxw:
            size -= 4
            f = self._f(role, size)
        return f

    def _text(self, d, xy, s, f, fill, anchor="la", shadow=None):
        s = self._safe(s)
        if shadow:
            sc, off = shadow
            d.text((xy[0] + off, xy[1] + off), s, font=f, fill=sc, anchor=anchor)
        d.text(xy, s, font=f, fill=fill, anchor=anchor)

    def _radial_bg(self, glow="accent", cy=0.42):
        W, H = self.W, self.H
        img = Image.new("RGBA", (W, H), self._c("bg"))
        for cx, cyy, col, st, r in [(0.5, cy, glow, 78, 0.42), (0.86, 0.92, "accent2", 40, 0.30)]:
            blob = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            db = ImageDraw.Draw(blob)
            R = int(W * r)
            db.ellipse([int(W*cx)-R, int(H*cyy)-R, int(W*cx)+R, int(H*cyy)+R],
                       fill=self._c(col, st))
            img.alpha_composite(blob.filter(ImageFilter.GaussianBlur(160)))
        d = ImageDraw.Draw(img)
        for x in range(0, W, 60):
            d.line([(x, 0), (x, H)], fill=(255, 255, 255, 8), width=1)
        for y in range(0, H, 60):
            d.line([(0, y), (W, y)], fill=(255, 255, 255, 8), width=1)
        return img

    def _shield(self, d, cx, cy, s, fill, outline=None, ow=0):
        pts = [(cx, cy-s), (cx+s*0.82, cy-s*0.55), (cx+s*0.82, cy+s*0.18),
               (cx, cy+s), (cx-s*0.82, cy+s*0.18), (cx-s*0.82, cy-s*0.55)]
        d.polygon(pts, fill=fill, outline=outline, width=ow)

    def _icon(self, d, kind, cx, cy, r, color):
        if kind == "dot":
            d.ellipse([cx-r, cy-r, cx+r, cy+r], fill=color)
        elif kind == "square":
            d.rounded_rectangle([cx-r, cy-r, cx+r, cy+r], radius=max(2, r//4), fill=color)
        elif kind == "triangle":
            d.polygon([(cx-r*0.7, cy-r), (cx-r*0.7, cy+r), (cx+r, cy)], fill=color)
        elif kind == "warn":
            d.polygon([(cx, cy-r), (cx+r*0.92, cy+r*0.7), (cx-r*0.92, cy+r*0.7)], fill=color)
            d.text((cx, cy+r*0.12), "!", font=self._f("bold", int(r)), fill=self._c("bg"), anchor="mm")

    def _rule(self, d, x, y, w, color, h=6):
        d.rounded_rectangle([x, y, x+w, y+h], radius=h//2, fill=color)

    # ---------- cards ----------
    def card(self, style, fields):
        W, H = self.W, self.H
        accent = fields.get("accent", "accent" if style != "yolo" else "accent2")
        glow = accent if style != "outro" else "accent"
        img = self._radial_bg(glow=glow, cy=0.4 if style == "hero" else 0.5)
        d = ImageDraw.Draw(img)
        if style == "hero":
            self._shield(d, W//2, 360, 92, self._c("panel"), outline=self._c(accent), ow=5)
            self._icon(d, "warn", W//2, 360, 34, self._c(accent))
            if fields.get("kicker"):
                self._text(d, (W//2, 520), fields["kicker"], self._f("demi", 30), self._c("accent2"), "mm")
            t = fields.get("title", "")
            self._text(d, (W//2, 600), t, self._fit(d, t, "bold", 116), self._c("ink"), "mm", ((0,0,0,180),3))
            self._rule(d, W//2-90, 690, 180, self._c(accent))
            if fields.get("subtitle"):
                self._text(d, (W//2, 752), fields["subtitle"], self._fit(d, fields["subtitle"], "medium", 40), self._c("sub"), "mm")
        elif style == "part":
            if fields.get("part"):
                self._text(d, (W//2, 430), f"PART  {fields['part']}", self._f("demi", 34), self._c(accent), "mm")
            t = fields.get("title", "")
            self._text(d, (W//2, 540), t, self._fit(d, t, "bold", 90), self._c("ink"), "mm", ((0,0,0,170),3))
            self._rule(d, W//2-90, 620, 180, self._c(accent))
            if fields.get("subtitle"):
                self._text(d, (W//2, 690), fields["subtitle"], self._fit(d, fields["subtitle"], "medium", 38), self._c("sub"), "mm")
        elif style == "outro":
            self._shield(d, W//2, 330, 76, self._c("panel"), outline=self._c("ok"), ow=5)
            self._icon(d, "dot", W//2, 326, 16, self._c("ok"))
            t = fields.get("title", "")
            self._text(d, (W//2, 470), t, self._fit(d, t, "bold", 74), self._c("ink"), "mm", ((0,0,0,170),3))
            self._rule(d, W//2-80, 540, 160, self._c(accent))
            chips = fields.get("chips", [])
            if chips:
                cf = self._f("medium", 32)
                widths = [self._tw(d, c, cf)[0] + 52 for c in chips]
                total = sum(widths) + 26*(len(chips)-1)
                x = W//2 - total//2; y = 600
                for c, w in zip(chips, widths):
                    d.rounded_rectangle([x, y, x+w, y+64], radius=32, fill=self._c("panel2"))
                    d.rounded_rectangle([x, y, x+w, y+64], radius=32, outline=self._c("line"), width=2)
                    self._text(d, (x+w//2, y+32), c, cf, self._c("ink"), "mm")
                    x += w + 26
            if fields.get("subtitle"):
                self._text(d, (W//2, 745), fields["subtitle"], self._fit(d, fields["subtitle"], "demi", 36), self._c("accent2"), "mm")
        return img.convert("RGB")

    def plate_text(self, fields):
        """Transparent full-frame layer for a title plate: 1-2 words, centred, sized as a
        share of frame height (`size`, default 10%), at `y` (0-1, default 0.5). `tone`
        light (default, white with a soft shadow) or dark (ink)."""
        W, H = self.W, self.H
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        t = fields.get("title", "")
        if not t:
            return img
        cap = H * float(fields.get("size", 10)) / 100   # ascender-to-baseline height
        f = self._fit(d, t, fields.get("weight", "regular"), int(cap / 0.73), maxw=W - 240, floor=0.4)
        dark = fields.get("tone") == "dark"
        fill = self._c("bg") if dark else (255, 255, 255, 255)
        shadow = None if dark else ((0, 0, 0, 120), 3)
        self._text(d, (W // 2, int(H * float(fields.get("y", 0.5)))), t, f, fill, "mm", shadow)
        if fields.get("subtitle"):
            sf = self._fit(d, fields["subtitle"], "medium", max(28, int(cap * 0.32)), maxw=W - 240)
            self._text(d, (W // 2, int(H * float(fields.get("y", 0.5)) + cap * 0.95)), fields["subtitle"], sf,
                       fill if dark else (255, 255, 255, 220), "mm", shadow)
        return img

    def tag(self, text="Generated"):
        """A small, quiet pill for labels such as "Generated" on AI imagery."""
        f = self._f("medium", 28)
        tmp = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
        tw, th = self._tw(tmp, text, f)
        cw, ch = tw + 36, 46
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=ch // 2, fill=(8, 9, 14, 150),
                            outline=(255, 255, 255, 70), width=1)
        self._text(d, (cw // 2, ch // 2), text, f, (255, 255, 255, 230), "mm")
        return img

    # ---------- overlays ----------
    def lower_third(self, kicker, title, accent="accent"):
        cw, ch = 1000, 200
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 40, 10, 150], radius=5, fill=self._c(accent))
        if kicker:
            self._text(d, (34, 46), kicker, self._f("demi", 30), self._c(accent), "la")
        y = 92
        for ln in str(title).split("|"):
            self._text(d, (34, y), ln.strip(), self._f("bold", 50), self._c("ink"), "la", ((0,0,0,160),2))
            y += 58
        return img

    def badge(self, icon, label, color, sub=None, big=False):
        lf = self._f("demi", 54 if big else 40)
        sff = self._f("medium", 30)
        tmp = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
        lw, lh = self._tw(tmp, label, lf)
        sw = self._tw(tmp, sub, sff)[0] if sub else 0
        icon_w = 96 if big else 72
        padx, pady = (40 if big else 30), (28 if big else 20)
        bw = padx + icon_w + 18 + max(lw, sw) + padx
        bh = pady*2 + lh + ((lh//2+10) if sub else 0) + (14 if big else 0)
        m = 40
        canvas = Image.new("RGBA", (bw+2*m, bh+2*m), (0, 0, 0, 0))
        d = ImageDraw.Draw(canvas)
        col = self._c(color)
        gl = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(gl).rounded_rectangle([m, m, m+bw, m+bh], radius=bh//2, fill=self._c(color, 140))
        canvas.alpha_composite(gl.filter(ImageFilter.GaussianBlur(26)))
        d.rounded_rectangle([m, m, m+bw, m+bh], radius=bh//2, fill=(14, 15, 22, 235))
        d.rounded_rectangle([m, m, m+bw, m+bh], radius=bh//2, outline=col, width=3)
        icx, icy = m+padx+icon_w//2, m+bh//2
        self._icon(d, icon, icx, icy, icon_w//2 - (6 if big else 4), col)
        tx = m+padx+icon_w+18
        if sub:
            self._text(d, (tx, m+pady-2), label, lf, self._c("ink"), "la")
            self._text(d, (tx, m+pady+lh+8), sub, sff, col, "la")
        else:
            self._text(d, (tx, icy), label, lf, self._c("ink"), "lm")
        return canvas

    def config_card(self, title, kicker, rows, width=760, height=None):
        height = height or (152 + 66*len(rows) + 40)
        # widen (never narrow) so each label and value keep a 40 px gap; cap at 60% of the frame
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        kf, vf = self._f("medium", 34), self._f("mono", 32)
        need = max([self._tw(probe, str(r[0]), kf)[0] + self._tw(probe, str(r[1]), vf)[0] + 140 for r in rows]
                   + [self._tw(probe, kicker, self._f("demi", 30))[0] + 150,
                      self._tw(probe, title or "", self._f("medium", 28))[0] + 150])
        cw, ch = min(max(width, need), int(self.W * 0.6)), height
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        gl = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(gl).rounded_rectangle([20, 20, cw-20, ch-20], radius=28, fill=self._c("accent", 70))
        img.alpha_composite(gl.filter(ImageFilter.GaussianBlur(30)))
        d.rounded_rectangle([20, 20, cw-20, ch-20], radius=28, fill=(13, 14, 21, 240))
        d.rounded_rectangle([20, 20, cw-20, ch-20], radius=28, outline=self._c("line"), width=2)
        self._icon(d, "square", 70, 78, 16, self._c("accent"))
        self._text(d, (100, 58), kicker, self._f("demi", 30), self._c("accent2"), "la")
        if title:
            self._text(d, (100, 86), title, self._f("medium", 28), self._c("sub"), "la")
        d.line([(44, 128), (cw-44, 128)], fill=self._c("line"), width=2)
        y = 152
        for row in rows:
            k, v = row[0], row[1]
            col = self._c(row[2]) if len(row) > 2 else self._c("ink")
            self._text(d, (50, y), str(k), self._f("medium", 34), self._c("sub"), "la")
            self._text(d, (cw-50, y+4), str(v), self._f("mono", 32), col, "ra")
            y += 66
        return img

    def vignette(self):
        W, H = self.W, self.H
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        v = Image.new("L", (W, H), 0)
        ImageDraw.Draw(v).ellipse([-W*0.25, -H*0.25, W*1.25, H*1.25], fill=255)
        v = v.filter(ImageFilter.GaussianBlur(220))
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 140))
        dark.putalpha(v.point(lambda p: 255 - p))
        img.alpha_composite(dark)
        return img

    def scrim_bottom(self):
        import numpy as np
        W, H = self.W, self.H
        ys = np.arange(H, dtype=np.float64)
        a = np.zeros(H, np.float64)
        m = ys >= H * 0.62
        a[m] = np.clip(200 * ((ys[m] - H*0.62) / (H*0.38)) ** 1.4, 0, 200)
        arr = np.zeros((H, W, 4), np.uint8)
        arr[..., 3] = a[:, None].astype(np.uint8)
        return Image.fromarray(arr, "RGBA")

    def alert_frame(self, color="danger"):
        W, H = self.W, self.H
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(gl).rounded_rectangle([14, 14, W-14, H-14], radius=26, outline=self._c(color), width=12)
        img.alpha_composite(gl.filter(ImageFilter.GaussianBlur(16)))
        ImageDraw.Draw(img).rounded_rectangle([18, 18, W-18, H-18], radius=24, outline=self._c(color, 235), width=5)
        return img

    def caption(self, text, color="ink"):
        cap = self.t.captions
        f = self._f(cap["font"], cap["size"])
        tmp = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
        tw, th = self._tw(tmp, text, f)
        padx, pady = 40, 22
        cw, ch = tw + 2*padx, th + 2*pady
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, cw, ch], radius=ch//3, fill=(8, 9, 14, 205))
        self._text(d, (cw//2, ch//2), text, f, self._c(color), "mm", ((0,0,0,200),2))
        return img
