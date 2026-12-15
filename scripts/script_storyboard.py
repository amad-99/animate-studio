"""Mode (c): parse a text/JSON script into a multi-scene storyboard, and paint each scene
offline as layered, cel-shaded anime backgrounds (sky, clouds, far / mid / near planes)
that feed true multi-plane parallax.

Script formats
--------------
JSON  - see examples/sample_script.json (``scenes`` list; every field optional except a description).
Text  - blocks separated by blank lines or ``Scene N:`` headings. Inside a block:
          [duration: 5] [camera: pan-right] [time: sunset] [setting: ocean] [particles: petals]
          [transition: fade] [image: path.png]       -> explicit tags
          > text   or   NARRATOR: text   or   "quoted" -> caption / narration line
          anything else                             -> scene description (keywords are inferred)
        A first line ``# Title`` or ``Title: ...`` names the video.
"""
from __future__ import annotations

import json
import math
import re
import textwrap
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SETTINGS = ["field", "mountains", "forest", "city", "ocean", "sakura"]
TIMES = ["day", "dawn", "sunset", "night"]

_KW = {
    "setting": {
        "sakura": ["sakura", "cherry", "blossom"],
        "city": ["city", "street", "tokyo", "rooftop", "building", "skyline", "urban", "neon", "alley", "town",
                 "skyscraper"],
        "ocean": ["ocean", "sea", "beach", "shore", "wave", "coast", "harbor", "harbour", "lake", "island"],
        "forest": ["forest", "woods", "tree", "jungle", "grove", "shrine", "pine"],
        "mountains": ["mountain", "peak", "cliff", "valley", "summit", "ridge", "canyon"],
        "field": ["field", "meadow", "grass", "plain", "countryside", "farm", "hill", "prairie"],
    },
    "time": {
        "night": ["night", "midnight", "moon", "stars", "starry", "dark sky"],
        "sunset": ["sunset", "dusk", "evening", "twilight", "golden hour", "orange sky"],
        "dawn": ["dawn", "sunrise", "morning", "daybreak"],
        "day": ["day", "noon", "afternoon", "bright", "sunny", "blue sky"],
    },
    "weather": {
        "rain": ["rain", "storm", "drizzle", "downpour", "thunder"],
        "snow": ["snow", "winter", "blizzard", "frost"],
        "petals": ["petal", "sakura", "blossom", "cherry"],
        "embers": ["ember", "fire", "flame", "battle", "burning", "spark", "explosion", "lava"],
        "fireflies": ["firefl"],
        "dust": ["dust", "sunbeam", "light rays", "haze", "motes"],
    },
    "camera": {
        "zoom-in": ["close-up", "close up", "zoom in", "push in", "approach", "focus on", "closer"],
        "zoom-out": ["reveal", "zoom out", "pull back", "wide shot", "vast", "panorama"],
        "pan-right": ["pan right", "pans right", "panning right", "sweeping", "travels", "journey", "across"],
        "pan-left": ["pan left", "pans left", "panning left"],
        "pan-up": ["look up", "tilt up", "rises", "sky above", "towering"],
        "pan-down": ["tilt down", "look down", "descends", "falls"],
    },
}
_FIGURE_KW = ["girl", "boy", "hero", "heroine", "figure", "someone", "person", "character", "samurai",
              "warrior", "traveler", "traveller", "wanderer", "protagonist", "she", "he", "stands", "silhouette"]


def _find(text: str, words, whole: bool = False) -> bool:
    end = r"\b" if whole else ""
    return any(re.search(r"\b" + re.escape(w) + end, text) for w in words)


def _infer(kind: str, text: str, default=None):
    for value, words in _KW[kind].items():
        if _find(text, words):
            return value
    return default


@dataclass
class Shot:
    index: int
    description: str
    setting: str = ""
    time_of_day: str = ""
    weather: str = ""
    camera: str = ""
    duration: float = 4.0
    caption: str = ""
    transition: str = ""
    image: str = ""
    video: str = ""
    prompt: str = ""
    figure: bool = False
    seed: int = 0
    extra: dict = field(default_factory=dict)

    def fill_defaults(self, prev: "Shot | None" = None):
        text = f"{self.description} {self.prompt}".lower()
        self.setting = self.setting or _infer("setting", text, prev.setting if prev else "field")
        self.time_of_day = self.time_of_day or _infer("time", text, prev.time_of_day if prev else "day")
        self.weather = self.weather or _infer("weather", text, "")
        self.camera = self.camera or _infer("camera", text, "auto")
        if not self.figure:
            self.figure = _find(text, _FIGURE_KW, whole=True)
        if self.setting not in SETTINGS:
            self.setting = _infer("setting", self.setting.lower(), "field")
        if self.time_of_day not in TIMES:
            self.time_of_day = _infer("time", self.time_of_day.lower(), "day")
        self.prompt = self.prompt or self.description
        return self


# ----------------------------------------------------------------------------- parsing
_TAG = re.compile(r"\[(\w[\w ]*?)\s*:\s*([^\]]+)\]")
_HEAD = re.compile(r"^\s*(scene|shot)\s*\d*\s*[:.\-)]\s*", re.I)
_CAP = re.compile(r"^\s*(narrator|narration|caption|v\.?o\.?|voice ?over)\s*:\s*", re.I)
_ALIASES = {"time": "time_of_day", "tod": "time_of_day", "particles": "weather", "fx": "weather",
            "length": "duration", "secs": "duration", "seconds": "duration", "cam": "camera",
            "text": "caption", "narration": "caption", "subtitle": "caption", "img": "image"}


def _shot_from_dict(i: int, d: dict, base_dir: Path) -> Shot:
    known = {f for f in Shot.__dataclass_fields__ if f not in ("index", "extra")}
    kw, extra = {}, {}
    for k, v in d.items():
        k2 = _ALIASES.get(k.lower(), k.lower())
        (kw if k2 in known else extra)[k2] = v
    if "duration" in kw:
        kw["duration"] = float(kw["duration"])
    for k in ("image", "video"):
        if kw.get(k) and not Path(kw[k]).is_absolute():
            kw[k] = str((base_dir / kw[k]).resolve())
    kw.setdefault("description", d.get("prompt", ""))
    return Shot(index=i, extra=extra, **kw)


def parse_script(source: str | Path) -> dict:
    """Parse a script file (JSON or text) or a raw text string into a storyboard dict."""
    p = Path(source) if len(str(source)) < 1024 else None
    if p is not None and p.is_file():
        text, base = p.read_text(encoding="utf-8"), p.parent
    else:
        text, base = str(source), Path.cwd()
    meta: dict = {"title": "", "style": None, "fps": None, "resolution": None, "voiceover": None, "bgm": None}
    shots: list[Shot] = []

    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        data = json.loads(text)
        scenes = data if isinstance(data, list) else data.get("scenes", [])
        if isinstance(data, dict):
            for k in meta:
                if data.get(k) is not None:
                    meta[k] = data[k]
            for k in ("voiceover", "bgm"):
                if meta[k] and not Path(meta[k]).is_absolute():
                    meta[k] = str((base / meta[k]).resolve())
        for i, sc in enumerate(scenes):
            shots.append(_shot_from_dict(i, sc if isinstance(sc, dict) else {"description": str(sc)}, base))
    else:
        blocks, cur = [], []
        for line in text.splitlines():
            s = line.strip()
            if not shots and not blocks and not cur and (s.startswith("# ") or s.lower().startswith("title:")):
                meta["title"] = s[2:].strip() if s.startswith("# ") else s.split(":", 1)[1].strip()
                continue
            if not s or _HEAD.match(s):
                if cur:
                    blocks.append(cur)
                cur = []
                if s:
                    rest = _HEAD.sub("", s)
                    if rest:
                        cur.append(rest)
                continue
            cur.append(s)
        if cur:
            blocks.append(cur)
        for i, blk in enumerate(blocks):
            d, desc, caps = {}, [], []
            for line in blk:
                for k, v in _TAG.findall(line):
                    d[k.strip().lower()] = v.strip()
                line = _TAG.sub("", line).strip()
                if not line:
                    continue
                if line.startswith(">"):
                    caps.append(line.lstrip("> ").strip())
                elif _CAP.match(line):
                    caps.append(_CAP.sub("", line).strip())
                elif len(line) > 1 and line[0] in "\"“" and line[-1] in "\"”":
                    caps.append(line[1:-1].strip())
                else:
                    desc.append(line)
            d["description"] = " ".join(desc)
            if caps and "caption" not in d:
                d["caption"] = " ".join(caps)
            shots.append(_shot_from_dict(i, d, base))

    if not shots:
        raise ValueError("The script contains no scenes")
    prev = None
    for i, s in enumerate(shots):
        s.index = i
        s.seed = s.seed or (1000 + i * 101)
        s.fill_defaults(prev)
        prev = s
    meta["scenes"] = shots
    return meta


def storyboard_to_json(board: dict) -> dict:
    out = {k: v for k, v in board.items() if k != "scenes"}
    out["scenes"] = [{k: v for k, v in asdict(s).items() if v not in ("", None, {}, False) or k == "index"}
                     for s in board["scenes"]]
    return out


# ----------------------------------------------------------------------------- palettes
_PAL = {
    "day": dict(top=(62, 128, 222), mid=(120, 178, 238), bottom=(196, 226, 246), sun=(255, 252, 232),
                far=(132, 168, 210), mid_land=(78, 134, 104), near=(52, 112, 60), cloud=(255, 255, 255),
                cloud_shade=(196, 212, 240), glow=(255, 250, 220), water=(50, 120, 190), light=(255, 248, 225)),
    "dawn": dict(top=(96, 128, 200), mid=(210, 170, 200), bottom=(255, 208, 178), sun=(255, 242, 214),
                 far=(166, 152, 192), mid_land=(110, 118, 150), near=(64, 82, 92), cloud=(255, 234, 226),
                 cloud_shade=(212, 176, 200), glow=(255, 210, 180), water=(110, 120, 170), light=(255, 225, 200)),
    "sunset": dict(top=(52, 58, 138), mid=(232, 116, 112), bottom=(255, 192, 112), sun=(255, 228, 160),
                   far=(156, 100, 140), mid_land=(96, 66, 108), near=(52, 36, 66), cloud=(255, 196, 160),
                   cloud_shade=(196, 110, 136), glow=(255, 170, 90), water=(120, 80, 120), light=(255, 196, 130)),
    "night": dict(top=(8, 12, 40), mid=(22, 32, 76), bottom=(44, 60, 116), sun=(236, 238, 255),
                  far=(36, 46, 88), mid_land=(24, 30, 62), near=(12, 14, 34), cloud=(70, 82, 132),
                  cloud_shade=(38, 44, 86), glow=(150, 170, 255), water=(20, 34, 74), light=(190, 205, 255)),
}


def _adjust(c, pal_style):
    sat = float(pal_style.get("saturation", 1.0))
    con = float(pal_style.get("contrast", 1.0))
    warm = float(pal_style.get("warmth", 0.0)) * 255
    r, g, b = c
    l = 0.299 * r + 0.587 * g + 0.114 * b
    r, g, b = (l + (x - l) * sat for x in (r, g, b))
    r, g, b = ((x - 128) * con + 128 for x in (r, g, b))
    r, g, b = r + warm, g + warm * 0.3, b - warm
    return tuple(int(min(255, max(0, round(x)))) for x in (r, g, b))


def _mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _scale(c, k):
    return tuple(int(min(255, max(0, x * k))) for x in c)


# ----------------------------------------------------------------------------- painting helpers
def _noise1d(n: int, rng, octaves: int = 5, rough: float = 0.5) -> np.ndarray:
    out = np.zeros(n, np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        pts = 3 + 2 ** (o + 1)
        vals = rng.uniform(-1, 1, pts)
        x = np.linspace(0, pts - 1, n)
        i0 = np.floor(x).astype(int)
        i1 = np.minimum(i0 + 1, pts - 1)
        f = x - i0
        f = (1 - np.cos(f * math.pi)) / 2
        out += amp * (vals[i0] * (1 - f) + vals[i1] * f)
        total += amp
        amp *= rough
    return out / total


def _layer(size):
    return Image.new("RGBA", size, (0, 0, 0, 0))


def _ridge_layer(size, ridge: np.ndarray, top_col, bot_col, rim_col=None, rim_px=0, snow=None):
    """Fill everything below ``ridge`` (y per column) with a vertical gradient + cel rim band."""
    W, H = size
    yy = np.arange(H, dtype=np.float32)[:, None]
    depth = yy - ridge[None, :]
    inside = depth >= 0
    t = np.clip(depth / max(H - ridge.min(), 1), 0, 1)[..., None]
    col = np.array(top_col, np.float32) * (1 - t) + np.array(bot_col, np.float32) * t
    if rim_col is not None and rim_px > 0:
        band = ((depth >= 0) & (depth < rim_px))[..., None]
        col = np.where(band, np.array(rim_col, np.float32), col)
    if snow is not None:
        snow_col, line = snow
        jag = rim_px * 3 * (0.6 + 0.4 * np.sin(np.arange(W) * 0.09))[None, :]
        cap = (depth >= 0) & (depth < jag * 2.2) & (ridge[None, :] < line)
        col = np.where(cap[..., None], np.array(snow_col, np.float32), col)
    alpha = inside.astype(np.float32)
    # 1px anti-aliased edge
    alpha = np.clip(depth + 1.0, 0, 1) * (depth > -1)
    rgba = np.dstack([np.clip(col, 0, 255), alpha[..., None] * 255]).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _cloud(draw_base, draw_light, cx, cy, width, rng, scale):
    n = int(rng.integers(4, 8))
    for k in range(n):
        x = cx - width / 2 + width * (k + 0.5) / n + rng.uniform(-0.1, 0.1) * width / n
        r = width / n * rng.uniform(0.8, 1.4) * (1.25 - abs(k - (n - 1) / 2) / n)
        draw_base.ellipse([x - r, cy - r * 1.1, x + r, cy + r * 0.6], fill=255)
        rl = r * 0.78
        draw_light.ellipse([x - rl - r * 0.15, cy - r * 1.2, x + rl - r * 0.15, cy + r * 0.25], fill=255)


def _sky(size, pal, tod, rng):
    W, H = size
    horizon = 0.66
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top, mid, bot = (np.array(pal[k], np.float32) for k in ("top", "mid", "bottom"))
    t1 = np.clip(y / (horizon * 0.6), 0, 1)
    t2 = np.clip((y - horizon * 0.6) / (horizon * 0.4), 0, 1)
    col = np.where((y < horizon * 0.6)[..., None], top * (1 - t1[..., None]) + mid * t1[..., None],
                   mid * (1 - t2[..., None]) + bot * t2[..., None])
    col = np.broadcast_to(col, (H, W, 3)).copy()
    sun = {"day": (0.74, 0.2), "dawn": (0.3, 0.56), "sunset": (0.66, 0.58), "night": (0.78, 0.2)}[tod]
    sx, sy = sun[0] * W, sun[1] * H
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.hypot(xx - sx, yy - sy) / H
    glow = np.exp(-d * (5 if tod in ("sunset", "dawn") else 9))[..., None]
    col = col + (np.array(pal["glow"], np.float32) - col) * glow * (0.75 if tod != "night" else 0.35)
    img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(img)
    if tod == "night":
        for _ in range(int(W * H / 2600)):
            x, yv = rng.uniform(0, W), rng.uniform(0, H * 0.6) ** 1.0
            b = int(rng.uniform(120, 255))
            r = rng.uniform(0.6, 1.6) * H / 720
            dr.ellipse([x - r, yv - r, x + r, yv + r], fill=(b, b, min(255, b + 20)))
        for _ in range(8):
            x, yv = rng.uniform(0, W), rng.uniform(0, H * 0.45)
            L = H * 0.012
            dr.line([(x - L, yv), (x + L, yv)], fill=(230, 235, 255), width=1)
            dr.line([(x, yv - L), (x, yv + L)], fill=(230, 235, 255), width=1)
    r = H * (0.045 if tod != "night" else 0.04)
    dr.ellipse([sx - r, sy - r, sx + r, sy + r], fill=pal["sun"])
    if tod == "night":  # crescent
        dr.ellipse([sx - r * 0.55, sy - r * 1.15, sx + r * 1.45, sy + r * 0.85], fill=tuple(int(v) for v in col[int(sy), min(W - 1, int(sx + r * 1.6))]))
    return img, (sun[0], sun[1]), horizon


def _clouds(size, pal, rng, count):
    W, H = size
    base = Image.new("L", size, 0)
    light = Image.new("L", size, 0)
    db, dl = ImageDraw.Draw(base), ImageDraw.Draw(light)
    for _ in range(count):
        _cloud(db, dl, rng.uniform(0, W), rng.uniform(0.1, 0.45) * H, rng.uniform(0.12, 0.3) * W, rng, H / 720)
    lay = _layer(size)
    lay.paste(Image.new("RGBA", size, (*pal["cloud_shade"], 255)), (0, 0), base)
    lm = Image.fromarray(np.minimum(np.asarray(light), np.asarray(base)))
    lay.paste(Image.new("RGBA", size, (*pal["cloud"], 255)), (0, 0), lm)
    return lay


def _trees(size, base_y: np.ndarray, col, hi_col, rng, count, h_range, kind="pine", xs=None):
    W, H = size
    lay = _layer(size)
    d = ImageDraw.Draw(lay)
    xs = np.asarray(xs, np.float32) * W if xs is not None else np.sort(rng.uniform(-0.02, 1.02, count)) * W
    for x in xs:
        by = float(base_y[int(min(max(x, 0), W - 1))]) + H * 0.01
        th = rng.uniform(*h_range) * H
        tw = th * rng.uniform(0.32, 0.45)
        if kind == "pine":
            for k in range(3):
                ty = by - th * (0.35 + 0.3 * k)
                ww = tw * (1 - 0.25 * k)
                d.polygon([(x, ty - th * 0.4), (x - ww / 2, ty + th * 0.15), (x + ww / 2, ty + th * 0.15)], fill=(*col, 255))
                d.polygon([(x, ty - th * 0.4), (x - ww * 0.18, ty + th * 0.1), (x - ww / 2, ty + th * 0.15)], fill=(*hi_col, 255))
        else:
            r = tw * 0.6
            d.rectangle([x - r * 0.12, by - th * 0.45, x + r * 0.12, by], fill=(*_scale(col, 0.7), 255))
            for k in range(5):
                ox, oy = rng.uniform(-0.5, 0.5) * r, -th * rng.uniform(0.5, 0.9)
                rr = r * rng.uniform(0.5, 0.8)
                d.ellipse([x + ox - rr, by + oy - rr, x + ox + rr, by + oy + rr], fill=(*col, 255))
                d.ellipse([x + ox - rr * 0.8, by + oy - rr, x + ox + rr * 0.3, by + oy + rr * 0.1], fill=(*hi_col, 255))
        d.rectangle([x - 1, by - th * 0.15, x + 1, by + H * 0.01], fill=(*_scale(col, 0.6), 255))
    return lay


def _city(size, ground: float, col, lit, night, rng, far=False):
    W, H = size
    lay = _layer(size)
    d = ImageDraw.Draw(lay)
    x = -rng.uniform(0, 0.03) * W
    gy = ground * H
    neon = [(255, 80, 170), (80, 230, 255), (255, 200, 80)]
    while x < W:
        bw = rng.uniform(0.035, 0.08 if not far else 0.05) * W
        bh = rng.uniform(0.12, 0.4 if not far else 0.3) * H
        top = gy - bh
        d.rectangle([x, top, x + bw, H], fill=(*col, 255))
        d.rectangle([x, top, x + bw * 0.18, H], fill=(*_mix(col, lit, 0.25), 255))   # lit face
        if rng.uniform() < 0.3:
            d.line([(x + bw * 0.5, top), (x + bw * 0.5, top - H * 0.04)], fill=(*col, 255), width=max(1, W // 600))
        if not far:
            ww, wh = bw / 7, H * 0.012
            for wy in np.arange(top + wh * 2, gy, wh * 2.6):
                for wx in np.arange(x + ww, x + bw - ww, ww * 2):
                    on = rng.uniform() < (0.35 if night else 0.5)
                    if on:
                        c = (255, 226, 140) if night else _mix(col, (200, 225, 250), 0.45)
                        d.rectangle([wx, wy, wx + ww, wy + wh], fill=(*c, 255))
            if night and rng.uniform() < 0.25:
                c = neon[int(rng.integers(0, 3))]
                sy = top + bh * rng.uniform(0.2, 0.6)
                d.rectangle([x + bw * 0.25, sy, x + bw * 0.4, sy + bh * 0.25], fill=(*c, 255))
        x += bw * rng.uniform(0.85, 1.05)
    return lay


def _figure(lay: Image.Image, x, ground_y, H, body_col, rim_col, scarf=(205, 48, 60), facing: int = 1):
    """A cloaked traveler seen from behind: spiky anime hair, flowing scarf, cel rim light.
    ``facing`` (+1/-1) is the side the light comes from; the scarf streams the other way."""
    d = ImageDraw.Draw(lay)
    h = H * 0.17
    sh_y = ground_y - h * 0.74          # shoulder line
    hx, hy, r = x, ground_y - h * 0.86, h * 0.085

    def body(dx, dy, col):
        d.polygon([(x - h * 0.11 + dx, sh_y + dy), (x + h * 0.11 + dx, sh_y + dy),
                   (x + h * 0.15 + dx, sh_y + h * 0.1 + dy),
                   (x + h * 0.2 - facing * h * 0.04 + dx, ground_y + dy),
                   (x - h * 0.18 - facing * h * 0.07 + dx, ground_y + dy),
                   (x - h * 0.15 + dx, sh_y + h * 0.1 + dy)], fill=col)
        d.ellipse([hx - r + dx, hy - r + dy, hx + r + dx, hy + r + dy], fill=col)
        for k, (ox, tip_x, tip_y) in enumerate([(-0.8, -1.5, -1.5), (-0.2, -0.4, -2.0), (0.5, 0.9, -1.8),
                                                 (0.9, 1.7, -0.9)]):   # spiky hair
            d.polygon([(hx + (ox - 0.45) * r + dx, hy - 0.2 * r + dy), (hx + (ox + 0.45) * r + dx, hy - 0.2 * r + dy),
                       (hx + tip_x * r + dx, hy + tip_y * r + dy)], fill=col)

    o = max(1.5, H * 0.004)
    body(facing * o, -o * 0.5, (*rim_col, 255))       # rim light peeks out on the lit side
    body(0, 0, (*body_col, 255))
    # scarf: neck band + two wavy tails streaming away from the light
    ny = sh_y - h * 0.01
    d.polygon([(x - h * 0.1, ny - h * 0.035), (x + h * 0.1, ny - h * 0.035),
               (x + h * 0.11, ny + h * 0.03), (x - h * 0.11, ny + h * 0.03)], fill=(*scarf, 255))
    for k, (L, droop) in enumerate([(0.45, 0.06), (0.32, 0.13)]):
        pts_top, pts_bot = [], []
        for i in range(9):
            t = i / 8
            px = x - facing * (h * 0.08 + t * h * L)
            py = ny + t * h * droop + math.sin(t * 5 + k) * h * 0.025
            wdt = h * 0.032 * (1 - 0.6 * t)
            pts_top.append((px, py - wdt))
            pts_bot.append((px, py + wdt))
        d.polygon(pts_top + pts_bot[::-1], fill=(*_scale(scarf, 1 - 0.15 * k), 255))


def _grass(lay, ground_fn, col, hi_col, H, W, rng, flowers=None):
    d = ImageDraw.Draw(lay)
    for _ in range(int(W / 5)):
        x = rng.uniform(0, W)
        gy = ground_fn(x) + rng.uniform(0.0, 0.12) * H
        L = rng.uniform(0.015, 0.045) * H
        lean = rng.uniform(-0.4, 0.4) * L
        d.line([(x, gy), (x + lean, gy - L)], fill=(*(hi_col if rng.uniform() < 0.4 else col), 255),
               width=max(1, int(H / 500)))
    if flowers:
        for _ in range(int(W / 25)):
            x = rng.uniform(0, W)
            gy = ground_fn(x) + rng.uniform(0.02, 0.15) * H
            r = H * 0.004
            d.ellipse([x - r, gy - r, x + r, gy + r], fill=(*flowers[int(rng.integers(0, len(flowers)))], 255))


def paint_scene(shot: Shot, size, style: dict | None = None, overscan: float = 1.22):
    """Paint a shot as layers. Returns (layers [(RGBA, depth)], meta {sun, horizon}).

    Uses the studio painterly renderer (Ghibli/TOHO skies, meadows, god-rays) as the
    primary offline path — never raw geometric placeholder blobs.
    """
    w, h = size
    W, H = int(w * overscan), int(h * overscan)
    S = (W, H)
    rng = np.random.default_rng(shot.seed)
    ps = (style or {}).get("palette", {})
    pal = {k: _adjust(v, ps) for k, v in _PAL[shot.time_of_day].items()}
    tod, setting = shot.time_of_day, shot.setting
    night = tod == "night"
    layers = []

    # --- Painterly plate (primary offline look) ---
    try:
        from scripts.painterly import render_landscape, cel_silhouette
        tod_map = {"dawn": "dawn", "day": "day", "sunset": "golden-hour", "night": "night"}
        plate = render_landscape(S, time_of_day=tod_map.get(tod, "day"), setting=setting or "field",
                                 t=0.0, seed=shot.seed, figure=False)
        layers.append((plate.convert("RGBA"), 0.15))
        # Soft near mist strip for parallax
        mist = Image.new("RGBA", S, (0, 0, 0, 0))
        md = ImageDraw.Draw(mist)
        mist_col = (*pal.get("bottom", (200, 210, 220))[:3], 50)
        md.rectangle([0, int(H * 0.72), W, H], fill=mist_col)
        mist = mist.filter(ImageFilter.GaussianBlur(max(6, W // 60)))
        layers.append((mist, 0.55))
        if shot.figure:
            layers.append((cel_silhouette(S, seed=shot.seed), 0.85))
        sun = (0.78, 0.12) if tod in ("sunset", "dawn") else (0.2, 0.08)
        return layers, {"sun": sun, "horizon": 0.58}
    except Exception:
        pass  # fall through to classic layered painter

    sky, sun, horizon = _sky(S, pal, tod, rng)
    layers.append((sky.convert("RGBA"), 0.0))
    if shot.weather != "rain":
        layers.append((_clouds(S, pal, rng, int(rng.integers(3, 7)) if not night else 3), 0.1))
    else:
        storm = _clouds(S, {**pal, "cloud": _scale(pal["cloud_shade"], 0.95),
                            "cloud_shade": _scale(pal["cloud_shade"], 0.7)}, rng, 12)
        layers.append((storm, 0.1))
    hy = horizon * H
    haze = 0.45 if not night else 0.25

    # far plane
    far_amp = {"mountains": 0.3, "ocean": 0.05, "city": 0.12}.get(setting, 0.16)
    ridge = hy - (0.5 + 0.5 * _noise1d(W, rng, 6, 0.55)) * far_amp * H - H * 0.02
    if setting == "ocean":   # a few soft island humps on the horizon
        humps = np.clip(_noise1d(W, rng, 3, 0.5) - 0.1, 0, None)
        ridge = hy + 2 - humps / max(float(humps.max()), 1e-6) * H * 0.05
    far_col = _mix(pal["far"], pal["bottom"], haze)
    if setting == "city":
        layers.append((_city(S, horizon + 0.02, far_col, pal["light"], night, rng, far=True), 0.25))
    else:
        layers.append((_ridge_layer(S, ridge, _mix(far_col, pal["light"], 0.12), far_col,
                                    _mix(far_col, pal["light"], 0.35), max(2, H // 240),
                                    (_mix(pal["light"], pal["bottom"], 0.2), hy - far_amp * H * 0.55)
                                    if setting == "mountains" else None), 0.25))

    # mid plane
    if setting == "ocean":
        water = np.zeros((H, W, 4), np.float32)
        y = np.arange(H, dtype=np.float32)[:, None]
        t = np.clip((y - hy) / (H - hy), 0, 1)
        wc = np.array(_mix(pal["water"], pal["bottom"], 0.5), np.float32) * (1 - t[..., None]) + \
            np.array(_scale(pal["water"], 0.7), np.float32) * t[..., None]
        water[..., :3] = np.broadcast_to(wc, (H, W, 3))
        water[..., 3] = (y >= hy).astype(np.float32) * 255
        wimg = Image.fromarray(water.astype(np.uint8), "RGBA")
        d = ImageDraw.Draw(wimg)
        sx = sun[0] * W
        for _ in range(int(W / 11)):
            yy = rng.uniform(hy + 2, H)
            k = (yy - hy) / (H - hy)
            near_sun = rng.uniform() < 0.55
            x = sx + rng.normal(0, W * (0.03 + 0.08 * k)) if near_sun else rng.uniform(0, W)
            L = rng.uniform(0.01, 0.05) * W * (0.3 + k)
            c = pal["sun"] if near_sun else _mix(pal["water"], pal["light"], 0.5)
            d.line([(x - L / 2, yy), (x + L / 2, yy)], fill=(*c, int(200 * (0.4 + k * 0.6))), width=max(1, int(H / 400 * (1 + k))))
        layers.append((wimg, 0.45))
        mid_ground = None
    else:
        amp = {"field": 0.08, "sakura": 0.08, "mountains": 0.18, "forest": 0.06, "city": 0.02}[setting]
        mid_ridge = hy + H * 0.02 - (0.5 + 0.5 * _noise1d(W, rng, 4, 0.45)) * amp * H
        mid_col = pal["mid_land"]
        if setting == "city":
            layers.append((_city(S, horizon + 0.08, _scale(pal["mid_land"], 0.85), pal["light"], night, rng), 0.5))
        else:
            mid = _ridge_layer(S, mid_ridge, _mix(mid_col, pal["light"], 0.12), _scale(mid_col, 0.8),
                               _mix(mid_col, pal["light"], 0.4), max(2, H // 300))
            if setting in ("forest", "mountains"):
                trees = _trees(S, mid_ridge, _scale(mid_col, 0.75), _mix(mid_col, pal["light"], 0.2), rng,
                               int(W / (14 if setting == "forest" else 40)), (0.06, 0.14))
                mid = Image.alpha_composite(mid, trees)
            layers.append((mid, 0.5))
        mid_ground = mid_ridge

    # near plane
    near_col = pal["near"]
    near_ridge = H * 0.86 - (0.5 + 0.5 * _noise1d(W, rng, 3, 0.4)) * H * 0.08
    if setting == "city":
        near = _layer(S)
        d = ImageDraw.Draw(near)
        top = H * 0.86
        d.rectangle([0, top, W, H], fill=(*_scale(near_col, 0.8), 255))
        d.rectangle([0, top, W, top + H * 0.012], fill=(*_mix(near_col, pal["light"], 0.35), 255))
        rail = top - H * 0.07
        lw = max(2, H // 220)
        d.line([(0, rail), (W, rail)], fill=(*near_col, 255), width=lw)
        for x in np.arange(0, W, W / 28):
            d.line([(x, rail), (x, top)], fill=(*near_col, 255), width=max(1, lw // 2))
        ground_fn = lambda x: top
    elif setting == "ocean":
        near = _ridge_layer(S, near_ridge + H * 0.04, _mix((222, 200, 160), pal["light"], 0.2),
                            _scale((200, 176, 136), 0.85 if not night else 0.4),
                            (250, 250, 250), max(3, H // 150))
        ground_fn = lambda x: float(near_ridge[int(min(max(x, 0), W - 1))] + H * 0.04)
    else:
        near = _ridge_layer(S, near_ridge, _mix(near_col, pal["light"], 0.15), _scale(near_col, 0.7),
                            _mix(near_col, pal["light"], 0.45), max(2, H // 260))
        ground_fn = lambda x: float(near_ridge[int(min(max(x, 0), W - 1))])
        flowers = [(255, 240, 120), (255, 255, 255), (255, 170, 200)] if setting in ("field", "sakura") and not night else None
        _grass(near, ground_fn, _scale(near_col, 0.85), _mix(near_col, pal["light"], 0.35), H, W, rng, flowers)
        if setting == "forest":
            side = _trees(S, np.full(W, H * 1.02), _scale(near_col, 0.55), _scale(near_col, 0.8), rng, 3,
                          (0.75, 0.95), kind="round", xs=[0.0, 0.09, 1.0])
            near = Image.alpha_composite(side, near)
        if setting == "sakura":
            d = ImageDraw.Draw(near)
            tx = W * (0.14 if sun[0] > 0.5 else 0.84)
            by = ground_fn(tx)
            bark = _scale(near_col, 0.55) if night else (78, 52, 58)
            d.polygon([(tx - W * 0.018, by), (tx + W * 0.018, by), (tx + W * 0.006, by - H * 0.42),
                       (tx - W * 0.008, by - H * 0.42)], fill=(*bark, 255))
            for ang in (-0.9, -0.4, 0.3, 0.8):
                d.line([(tx, by - H * 0.35), (tx + math.sin(ang) * W * 0.12, by - H * (0.5 + 0.08 * math.cos(ang)))],
                       fill=(*bark, 255), width=max(2, H // 140))
            pink, pink_hi = _adjust((244, 170, 196), ps), _adjust((255, 214, 228), ps)
            if night:
                pink, pink_hi = _scale(pink, 0.55), _scale(pink_hi, 0.6)
            for _ in range(26):
                cx = tx + rng.normal(0, W * 0.07)
                cy = by - H * rng.uniform(0.38, 0.62)
                r = H * rng.uniform(0.05, 0.09)
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*pink, 255))
                d.ellipse([cx - r * 0.8, cy - r, cx + r * 0.4, cy + r * 0.2], fill=(*pink_hi, 255))
    if shot.figure:
        fx = W * (0.62 if sun[0] < 0.5 else 0.38)
        _figure(near, fx, ground_fn(fx) + H * 0.01, H, _scale(near_col, 0.5 if not night else 0.6),
                _mix(pal["glow"], (255, 255, 255), 0.3), facing=1 if sun[0] > 0.5 else -1)
    layers.append((near, 0.9))
    return layers, {"sun": sun, "horizon": horizon, "size": S}


def flatten(layers) -> Image.Image:
    base = layers[0][0].convert("RGBA")
    for img, _ in layers[1:]:
        base = Image.alpha_composite(base, img.convert("RGBA"))
    return base.convert("RGB")


# ----------------------------------------------------------------------------- contact sheet
def contact_sheet(board: dict, thumbs: list[Image.Image], path: Path, cols: int = 3) -> Path:
    from scripts.renderer import load_font
    tw, th = 384, 216
    pad, text_h = 18, 92
    n = len(thumbs)
    rows = math.ceil(n / cols)
    title_h = 60
    W = cols * (tw + pad) + pad
    H = title_h + rows * (th + text_h + pad) + pad
    sheet = Image.new("RGB", (W, H), (24, 22, 30))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), board.get("title") or "Storyboard", font=load_font(26), fill=(255, 255, 255))
    f_small, f_bold = load_font(13), load_font(15)
    for i, (shot, im) in enumerate(zip(board["scenes"], thumbs)):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = title_h + r * (th + text_h + pad)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
        d.rectangle([x, y, x + tw - 1, y + th - 1], outline=(90, 86, 110))
        d.text((x, y + th + 6), f"#{i + 1}  {shot.duration:.1f}s  {shot.setting} / {shot.time_of_day} / {shot.camera}"
               + (f" / {shot.weather}" if shot.weather else ""), font=f_bold, fill=(255, 200, 120))
        lines = textwrap.wrap(shot.description or "(no description)", 52)[:3]
        if shot.caption:
            lines = lines[:2] + textwrap.wrap(f'"{shot.caption}"', 52)[:2]
        for k, line in enumerate(lines[:4]):
            d.text((x, y + th + 28 + k * 16), line, font=f_small, fill=(220, 218, 230))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
    return path
