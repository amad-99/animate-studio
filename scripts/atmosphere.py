"""Engine 3: particles (embers / petals / dust / rain / snow / fireflies), glow, light rays
and transitions.

Particles are stateless: every particle's position is a pure function of time, so any
frame can be rendered independently and the result is fully deterministic for a seed.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from scripts.ken_burns import ease

PARTICLE_KINDS = ["none", "dust", "petals", "embers", "rain", "snow", "fireflies"]
TRANSITIONS = ["cut", "crossfade", "fade", "flash", "wipe", "wipe-left", "wipe-up", "wipe-down", "whip", "zoom"]

# count is per 1280x720 at density 1.0; speeds are in frame-heights per second
_KINDS = {
    "dust":      dict(count=90,  size=(1.5, 4.0), vx=(-0.01, 0.02), vy=(-0.025, 0.01), sway=0.012, freq=(0.15, 0.45),
                      alpha=(70, 170), colors=[(255, 240, 210), (255, 225, 180)], glow=0.5),
    "petals":    dict(count=55,  size=(4.0, 9.0), vx=(0.03, 0.07), vy=(0.06, 0.13), sway=0.03, freq=(0.4, 0.9),
                      alpha=(190, 245), colors=[(255, 190, 210), (255, 215, 228), (250, 170, 195), (255, 236, 242)],
                      glow=0.0),
    "embers":    dict(count=70,  size=(1.4, 3.4), vx=(-0.02, 0.03), vy=(-0.18, -0.07), sway=0.02, freq=(0.8, 1.8),
                      alpha=(170, 255), colors=[(255, 150, 40), (255, 200, 90), (255, 100, 30)], glow=1.2),
    "rain":      dict(count=260, size=(18.0, 40.0), vx=(0.32, 0.38), vy=(1.2, 1.8), sway=0.0, freq=(0, 0),
                      alpha=(60, 130), colors=[(205, 215, 235)], glow=0.0),
    "snow":      dict(count=140, size=(1.5, 4.5), vx=(-0.01, 0.02), vy=(0.04, 0.1), sway=0.025, freq=(0.25, 0.7),
                      alpha=(160, 235), colors=[(255, 255, 255), (235, 242, 255)], glow=0.25),
    "fireflies": dict(count=30,  size=(1.8, 3.6), vx=(-0.01, 0.01), vy=(-0.01, 0.01), sway=0.05, freq=(0.1, 0.3),
                      alpha=(200, 255), colors=[(210, 255, 120), (240, 255, 160)], glow=1.5),
}


class ParticleSystem:
    def __init__(self, kind: str, size, density: float = 0.6, seed: int = 0, wind: float = 0.0):
        if kind not in PARTICLE_KINDS:
            raise ValueError(f"Unknown particles '{kind}'. Choose from: {', '.join(PARTICLE_KINDS)}")
        self.kind = kind
        self.w, self.h = size
        if kind == "none":
            self.n = 0
            return
        spec = _KINDS[kind]
        self.spec = spec
        rng = np.random.default_rng(seed + 7919)
        n = int(spec["count"] * max(density, 0.0) * (self.w * self.h) / (1280 * 720))
        self.n = n = max(n, 4)
        self.depth = rng.uniform(0, 1, n) ** 1.5
        depth_size = 0.6 + 0.9 * self.depth
        depth_speed = 0.6 + 0.8 * self.depth
        px = self.h / 720.0
        self.x0 = rng.uniform(0, 1, n)
        self.y0 = rng.uniform(0, 1, n)
        self.size = rng.uniform(*spec["size"], n) * depth_size * px
        self.vx = (rng.uniform(*spec["vx"], n) + wind) * depth_speed * self.h / self.w
        self.vy = rng.uniform(*spec["vy"], n) * depth_speed
        self.freq = rng.uniform(*spec["freq"], n) if spec["freq"][1] > 0 else np.zeros(n)
        self.phase = rng.uniform(0, 2 * math.pi, n)
        self.spin = rng.uniform(1.0, 3.0, n) * rng.choice([-1, 1], n)
        self.alpha = rng.uniform(*spec["alpha"], n)
        self.color = rng.integers(0, len(spec["colors"]), n)

    def positions(self, t: float):
        m = 0.06
        sway = self.spec["sway"] * np.sin(self.freq * 2 * math.pi * t + self.phase)
        x = np.mod(self.x0 + self.vx * t + sway + m, 1 + 2 * m) - m
        y = np.mod(self.y0 + self.vy * t + m, 1 + 2 * m) - m
        if self.kind == "fireflies":
            y = y + 0.03 * np.sin(self.freq * 3.1 * t + self.phase * 1.7)
        return x * self.w, y * self.h

    def render(self, frame: Image.Image, t: float) -> Image.Image:
        if self.n == 0:
            return frame
        spec = self.spec
        frame = frame.convert("RGB")
        if self.kind == "rain":  # wet, cool overcast cast
            frame = ImageChops.multiply(frame, Image.new("RGB", frame.size, (214, 222, 238)))
        xs, ys = self.positions(t)
        alpha = self.alpha.copy()
        if self.kind == "embers":
            alpha *= 0.55 + 0.45 * np.sin(9 * t + self.phase * 3)
        elif self.kind == "fireflies":
            alpha *= np.clip(np.sin(1.4 * t + self.phase), 0, 1) ** 2
        alpha = np.clip(alpha, 0, 255)

        far = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        # near (large, out-of-focus) particles are drawn at half size and upscaled: free soft blur
        near = Image.new("RGBA", (max(1, self.w // 2), max(1, self.h // 2)), (0, 0, 0, 0))
        df, dn = ImageDraw.Draw(far), ImageDraw.Draw(near)
        glow_amt = spec["glow"]
        if glow_amt > 0:
            gw, gh = max(1, self.w // 3), max(1, self.h // 3)
            glow = Image.new("RGB", (gw, gh), (0, 0, 0))
            dg = ImageDraw.Draw(glow)

        for i in range(self.n):
            a = int(alpha[i])
            if a < 4:
                continue
            x, y, r = float(xs[i]), float(ys[i]), float(self.size[i])
            col = spec["colors"][self.color[i]]
            is_near = self.depth[i] > 0.7
            d = dn if is_near else df
            gx, gy, gs = x, y, r                      # full-res copies for the glow pass
            if is_near:
                x, y, r = x / 2, y / 2, r / 2
            if self.kind == "rain":
                ln = r
                dx = self.vx[i] * self.w / max(self.vy[i] * self.h, 1e-6) * ln
                d.line([(x, y), (x - dx, y - ln)], fill=(*col, a), width=1)
            elif self.kind == "petals":
                ang = self.spin[i] * t + self.phase[i]
                flip = 0.35 + 0.65 * abs(math.cos(self.spin[i] * 1.7 * t + self.phase[i]))
                ra, rb = r, r * 0.55 * flip
                ca, sa = math.cos(ang), math.sin(ang)
                pts = []
                for k in range(10):
                    th = 2 * math.pi * k / 10
                    ex, ey = ra * math.cos(th), rb * math.sin(th)
                    pts.append((x + ex * ca - ey * sa, y + ex * sa + ey * ca))
                d.polygon(pts, fill=(*col, a))
            else:
                d.ellipse([x - r, y - r, x + r, y + r], fill=(*col, a))
            if glow_amt > 0:
                gr = gs + 1.5
                k = a / 255.0 * glow_amt
                gc = tuple(int(c * min(k, 1.0)) for c in col)
                dg.ellipse([gx / 3 - gr, gy / 3 - gr, gx / 3 + gr, gy / 3 + gr], fill=gc)

        if glow_amt > 0:
            glow = glow.filter(ImageFilter.GaussianBlur(3)).resize(frame.size, Image.BILINEAR)
            frame = ImageChops.screen(frame, glow)
        out = Image.alpha_composite(frame.convert("RGBA"), far)
        out = Image.alpha_composite(out, near.resize(frame.size, Image.BILINEAR))
        return out.convert("RGB")


class LightRays:
    """Soft god-rays fanning from a point (normalized coords), screen-blended and breathing."""

    def __init__(self, size, strength: float = 0.35, origin=(0.2, -0.15), color=(255, 236, 200), seed: int = 0):
        self.w, self.h = size
        self.strength = strength
        self.color = np.array(color, np.float32) / 255.0
        sw, sh = max(1, self.w // 4), max(1, self.h // 4)
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        ox, oy = origin[0] * sw, origin[1] * sh
        ang = np.arctan2(yy - oy, xx - ox)
        dist = np.hypot(xx - ox, yy - oy) / np.hypot(sw, sh)
        rng = np.random.default_rng(seed + 31)
        masks = []
        for _ in range(2):
            table = rng.uniform(0, 1, 64) ** 3
            idx = (ang - ang.min()) / max(np.ptp(ang), 1e-6) * 63
            i0 = np.floor(idx).astype(int)
            fr = idx - i0
            v = table[i0] * (1 - fr) + table[np.minimum(i0 + 1, 63)] * fr
            v = v * np.clip(1.1 - dist * 1.3, 0, 1)
            img = Image.fromarray((np.clip(v, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
            masks.append(np.asarray(img.resize((self.w, self.h), Image.BILINEAR), dtype=np.float32) / 255.0)
        self.masks = masks

    def render(self, frame: Image.Image, t: float) -> Image.Image:
        if self.strength <= 0:
            return frame
        k = 0.5 + 0.5 * math.sin(t * 0.7)
        m = (self.masks[0] * k + self.masks[1] * (1 - k)) * self.strength * (0.8 + 0.2 * math.sin(t * 1.3))
        a = np.asarray(frame.convert("RGB"), dtype=np.float32) / 255.0
        g = m[..., None] * self.color
        a = 1 - (1 - a) * (1 - g)
        return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


def glow(frame: Image.Image, threshold: float = 0.8, radius: float = 12, strength: float = 0.3) -> Image.Image:
    """Per-frame bloom for moving content (static sources are bloomed by the style engine)."""
    a = np.asarray(frame.convert("RGB"), dtype=np.float32) / 255.0
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mask = np.clip((lum - threshold) / max(1 - threshold, 1e-6), 0, 1)[..., None]
    bright = Image.fromarray((a * mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
    g = np.asarray(bright, dtype=np.float32) / 255.0 * strength
    return Image.fromarray((np.clip(1 - (1 - a) * (1 - g), 0, 1) * 255 + 0.5).astype(np.uint8))


# ----------------------------------------------------------------------------- transitions
def _hblur(img: Image.Image, k: float) -> Image.Image:
    if k <= 1.05:
        return img
    w, h = img.size
    return img.resize((max(1, int(w / k)), h), Image.BILINEAR).resize((w, h), Image.BILINEAR)


def transition(kind: str, a: Image.Image, b: Image.Image, p: float) -> Image.Image:
    """Blend outgoing frame ``a`` into incoming frame ``b`` at progress ``p`` (0..1)."""
    p = min(max(p, 0.0), 1.0)
    if kind == "cut":
        return a if p < 0.5 else b
    if kind == "fade":
        black = Image.new("RGB", a.size, (0, 0, 0))
        return Image.blend(a, black, p * 2) if p < 0.5 else Image.blend(black, b, (p - 0.5) * 2)
    if kind == "flash":
        white = Image.new("RGB", a.size, (255, 255, 255))
        if p < 0.35:
            return Image.blend(a, white, ease("ease_in", p / 0.35))
        return Image.blend(white, b, ease("ease_out", (p - 0.35) / 0.65))
    if kind.startswith("wipe"):
        # directional soft-edged wipe; "wipe" = left-to-right, with a bright leading edge
        w, h = a.size
        direction = kind.split("-", 1)[1] if "-" in kind else "right"
        e = ease("ease_in_out", p)
        horiz = direction in ("right", "left")
        n = w if horiz else h
        feather = max(2, int(n * 0.06))
        pos = e * (n + 2 * feather) - feather
        ramp = np.clip((pos - np.arange(n, dtype=np.float32)) / feather + 0.5, 0, 1)
        if direction in ("left", "up"):
            ramp = ramp[::-1]
        m = np.broadcast_to(ramp[None, :] if horiz else ramp[:, None], (h, w))
        mask = Image.fromarray((m * 255).astype(np.uint8), "L")
        out = Image.composite(b, a, mask)
        edge = np.clip(1 - np.abs(m - 0.5) * 2, 0, 1) ** 2 * 0.6
        if edge.max() > 0:
            out = Image.composite(Image.new("RGB", a.size, (255, 255, 255)), out,
                                  Image.fromarray((edge * 255).astype(np.uint8), "L"))
        return out
    if kind == "whip":
        w, h = a.size
        e = ease("ease_in_out", p)
        k = 1 + 40 * math.sin(math.pi * p)
        off = int(e * w)
        canvas = Image.new("RGB", (w, h))
        canvas.paste(a, (-off, 0))
        canvas.paste(b, (w - off, 0))
        return _hblur(canvas, k)
    if kind == "zoom":
        w, h = a.size
        s = 1 + 0.35 * ease("ease_in", p)
        cw, ch = w / s, h / s
        za = a.crop((int((w - cw) / 2), int((h - ch) / 2), int((w + cw) / 2), int((h + ch) / 2))).resize(a.size)
        return Image.blend(za, b, ease("ease_in_out", p))
    return Image.blend(a, b, ease("ease_in_out", p))  # crossfade
