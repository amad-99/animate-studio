"""Engine 2: manga page -> panel sequence.

* Panel detection by recursive XY-cut on gutters (works for the usual white- or black-gutter
  page layouts), with right-to-left reading order by default.
* Smart crop: panels close to the output aspect are cover-cropped and zoomed toward their
  visual focus; tall or wide panels pan along their long axis; extreme shapes are fitted onto
  a blurred backdrop of themselves.
* Speed lines: radial manga focus lines on high-energy panels (or always / never).
* Planning: every panel gets a mood (calm / dynamic / action), a motion prompt for the cloud
  animator and sound-effect cues. Plans export to JSON (+ one PNG per panel) so they can be
  reviewed and refined, then rendered with ``--plan``.
* Building: AI-animated clips (``scripts/panel_animator.py``) or the offline treatment, both
  with impact frames and camera shake synced to the SFX (``scripts/manga_fx.py``).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from scripts.ken_burns import CameraPath, KenBurns, prepare_source
from scripts.renderer import Clip
from scripts.style_engine import StyleEngine, smoothstep, sobel

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


def _natural_key(p: Path):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", p.name)]


def collect_pages(inputs) -> list[Path]:
    pages: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            pages += sorted((f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS), key=_natural_key)
        elif p.is_file():
            pages.append(p)
        else:
            raise FileNotFoundError(f"Manga page not found: {p}")
    if not pages:
        raise FileNotFoundError("No manga page images found in the given inputs")
    return pages


# ----------------------------------------------------------------------------- detection
def _segments(gutter: np.ndarray, min_gap: int):
    """Split an axis into content segments separated by gutter runs of length >= min_gap."""
    segs, start, i, n = [], None, 0, len(gutter)
    while i < n:
        if gutter[i]:
            j = i
            while j < n and gutter[j]:
                j += 1
            if j - i >= min_gap or i == 0 or j == n:
                if start is not None:
                    segs.append((start, i))
                    start = None
            elif start is None:
                start = i
            i = j
        else:
            if start is None:
                start = i
            i += 1
    if start is not None:
        segs.append((start, n))
    return segs


def detect_panels(page: Image.Image, rtl: bool = True, min_area: float = 0.015, tol: int = 28,
                  gutter_ink: float = 0.02):
    """Return panel boxes (x0, y0, x1, y1) in reading order.

    The gutter is the page-coloured area *connected to the page margin* (flood fill), so
    white space enclosed by panel borders stays part of its panel. A row/column then counts
    as gutter when at most ``gutter_ink`` of it is content, so stray strokes or sound effects
    crossing a gutter do not merge panels."""
    g = np.asarray(page.convert("L"), dtype=np.int16)
    H, W = g.shape
    border = np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])
    bg = int(np.median(border))
    ink = np.abs(g - bg) > tol
    # bg-like = 255, ink = 0; thicken ink by 1px to seal hairline gaps in panel borders
    bgmask = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))
    padded = Image.new("L", (W + 2, H + 2), 255)
    padded.paste(bgmask, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128, thresh=0)
    reach = np.asarray(padded, dtype=np.uint8)[1:-1, 1:-1] == 128
    min_gap = max(3, int(min(W, H) * 0.006))
    enclosed = _xy_cut(~reach, rtl, gutter_ink, min_gap, min_area)
    if len(enclosed) > 1:
        return enclosed
    # borderless art, or gutters walled off by crossing strokes: fall back to raw ink
    return _xy_cut(ink, rtl, gutter_ink, min_gap, min_area) or [(0, 0, W, H)]


def _xy_cut(content: np.ndarray, rtl: bool, gutter_ink: float, min_gap: int, min_area: float):
    """Recursive XY-cut of a boolean content mask into boxes in reading order."""
    H, W = content.shape
    boxes = []

    def trim(x0, y0, x1, y1):
        sub = content[y0:y1, x0:x1]
        rows = np.flatnonzero(sub.any(1))
        cols = np.flatnonzero(sub.any(0))
        if rows.size == 0 or cols.size == 0:
            return None
        return x0 + cols[0], y0 + rows[0], x0 + cols[-1] + 1, y0 + rows[-1] + 1

    def cut(box, depth=0):
        box = trim(*box)
        if box is None:
            return
        x0, y0, x1, y1 = box
        sub = content[y0:y1, x0:x1]
        if depth < 12:
            segs = _segments(sub.mean(1) <= gutter_ink, min_gap)
            if len(segs) > 1:
                for a, b in segs:
                    cut((x0, y0 + a, x1, y0 + b), depth + 1)
                return
            segs = _segments(sub.mean(0) <= gutter_ink, min_gap)
            if len(segs) > 1:
                for a, b in (reversed(segs) if rtl else segs):
                    cut((x0 + a, y0, x0 + b, y1), depth + 1)
                return
        boxes.append((int(x0), int(y0), int(x1), int(y1)))

    cut((0, 0, W, H))
    return [b for b in boxes if (b[2] - b[0]) * (b[3] - b[1]) >= min_area * W * H
            and (b[2] - b[0]) > W * 0.05 and (b[3] - b[1]) > H * 0.03]


def debug_panels(page: Image.Image, boxes) -> Image.Image:
    img = page.convert("RGB")
    d = ImageDraw.Draw(img)
    lw = max(3, img.width // 300)
    for i, (x0, y0, x1, y1) in enumerate(boxes, 1):
        d.rectangle([x0, y0, x1, y1], outline=(255, 40, 80), width=lw)
        d.rectangle([x0, y0, x0 + 18 * lw, y0 + 12 * lw], fill=(255, 40, 80))
        d.text((x0 + 3 * lw, y0 + 2 * lw), str(i), fill=(255, 255, 255))
    return img


# ----------------------------------------------------------------------------- analysis
def analyze_panel(img: Image.Image):
    """Return (focus (x, y) normalized, energy 0..1) from edge density."""
    small = ImageOps.contain(img.convert("L"), (256, 256))
    g = np.asarray(small, dtype=np.float32) / 255.0
    e = sobel(g)
    wgt = e ** 2
    tot = wgt.sum()
    h, w = g.shape
    if tot < 1e-6:
        return (0.5, 0.45), 0.0
    yy, xx = np.mgrid[0:h, 0:w]
    fx = float((wgt * xx).sum() / tot / max(w - 1, 1))
    fy = float((wgt * yy).sum() / tot / max(h - 1, 1))
    focus = (0.5 + (fx - 0.5) * 0.6, 0.45 + (fy - 0.45) * 0.6)
    energy = float((e > 0.25).mean())
    return focus, energy


def panel_motion(img: Image.Image) -> dict:
    """Action cues that survive screentone: edge energy after blurring the dot pattern away,
    radial line coherence (focus/speed lines converge on a point) and orientation coherence
    (parallel motion lines)."""
    small = ImageOps.contain(img.convert("L"), (256, 256)).filter(ImageFilter.GaussianBlur(1.6))
    g = np.asarray(small, dtype=np.float32) / 255.0
    gy, gx = np.gradient(g)
    m = np.hypot(gx, gy)
    if m.max() < 1e-4:
        return {"energy": 0.0, "radial": 0.0, "coherence": 0.0}
    strong = m > np.percentile(m, 85)
    h, w = g.shape
    yy, xx = np.mgrid[0:h, 0:w]
    wgt = m ** 2
    cx, cy = (wgt * xx).sum() / wgt.sum(), (wgt * yy).sum() / wgt.sum()
    rx, ry = xx - cx, yy - cy
    cos = np.abs((gx * rx + gy * ry) / (m * np.hypot(rx, ry) + 1e-9))
    radial = 1.0 - float(cos[strong].mean()) / 0.637          # 0 = random strokes, 1 = perfect radial
    jxx, jxy = (gx * gx - gy * gy)[strong].sum(), (2 * gx * gy)[strong].sum()
    coherence = float(np.hypot(jxx, jxy) / ((gx * gx + gy * gy)[strong].sum() + 1e-9))
    energy = float((sobel(g) > 0.25).mean())
    return {"energy": round(energy, 3), "radial": round(radial, 3), "coherence": round(coherence, 3)}


def compose_panel(panel: Image.Image, out_size, rtl: bool = True):
    """Return (image, motion) adapted to the output aspect ratio."""
    w, h = out_size
    pw, ph = panel.size
    r = (pw / ph) / (w / h)
    if 0.7 <= r <= 1.45:
        return panel, "zoom-in"
    if 0.38 <= r < 0.7:
        return panel, "pan-down"
    if 1.45 < r <= 2.8:
        return panel, "pan-left" if rtl else "pan-right"
    # fit onto a blurred, darkened backdrop of itself
    oa = w / h
    if pw / ph > oa:
        cw = int(pw / 0.88)
        ch = int(cw / oa)
    else:
        ch = int(ph / 0.88)
        cw = int(ch * oa)
    bg = ImageOps.fit(panel.convert("RGB"), (cw, ch), Image.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(max(4, cw // 40)))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (12, 10, 18)), 0.5)
    shadow = Image.new("L", (cw, ch), 0)
    px, py = (cw - pw) // 2, (ch - ph) // 2
    off = max(4, cw // 120)
    ImageDraw.Draw(shadow).rectangle([px + off, py + off, px + pw + off, py + ph + off], fill=170)
    shadow = shadow.filter(ImageFilter.GaussianBlur(off * 2))
    bg.paste(Image.new("RGB", bg.size, (0, 0, 0)), (0, 0), shadow)
    border = max(2, pw // 160)
    bg.paste(Image.new("RGB", (pw + 2 * border, ph + 2 * border), (245, 242, 235)), (px - border, py - border))
    bg.paste(panel.convert("RGB"), (px, py))
    return bg, "zoom-in"


# ----------------------------------------------------------------------------- speed lines
class SpeedLines:
    def __init__(self, size, center=(0.5, 0.5), dark: bool = True, seed: int = 0, count: int = 110):
        self.w, self.h = size
        self.cx, self.cy = center[0] * self.w, center[1] * self.h
        self.color = (12, 10, 16) if dark else (250, 250, 255)
        self.seed, self.count = seed, count
        self.R = math.hypot(self.w, self.h) * 0.75

    def render(self, frame: Image.Image, t: float, strength: float = 1.0) -> Image.Image:
        if strength <= 0.01:
            return frame
        rng = np.random.default_rng(self.seed * 977 + int(t * 12))  # re-scribble 12x per second
        mask = Image.new("L", (self.w, self.h), 0)
        d = ImageDraw.Draw(mask)
        for _ in range(self.count):
            th = rng.uniform(0, 2 * math.pi)
            dth = rng.uniform(0.002, 0.011)
            rin = self.R * rng.uniform(0.42, 0.7)
            pts = [(self.cx + rin * math.cos(th), self.cy + rin * math.sin(th)),
                   (self.cx + self.R * 1.6 * math.cos(th - dth), self.cy + self.R * 1.6 * math.sin(th - dth)),
                   (self.cx + self.R * 1.6 * math.cos(th + dth), self.cy + self.R * 1.6 * math.sin(th + dth))]
            d.polygon(pts, fill=int(255 * rng.uniform(0.55, 0.95)))
        mask = mask.filter(ImageFilter.GaussianBlur(0.7))
        if strength < 1:
            mask = mask.point(lambda v: int(v * strength))
        frame = frame.convert("RGB")
        frame.paste(Image.new("RGB", frame.size, self.color), (0, 0), mask)
        return frame


# ----------------------------------------------------------------------------- planning
ACTION_SFX = [("impact", 0.34), ("heavy_impact", 0.2), ("slash", 0.2), ("punch_flurry", 0.14), ("clang", 0.12)]
FOCUS_SFX = [("heavy_impact", 0.35), ("impact", 0.3), ("hit_sting", 0.2), ("punch_flurry", 0.15)]


def _mood(mo: dict, sensitivity: float = 1.0) -> str:
    """calm / dynamic / action. ``sensitivity`` > 1 calls more panels action (style dependent)."""
    s = sensitivity
    if mo["radial"] >= 0.3 / s or mo["coherence"] >= 0.6 / s or mo["energy"] >= 0.11 / s:
        return "action"
    if mo["radial"] >= 0.15 / s or mo["energy"] >= 0.05 / s:
        return "dynamic"
    return "calm"


def auto_sfx(mood: str, dur: float, mo: dict, rng, avoid: str | None = None) -> list[dict]:
    """Sound cues for a panel from its visual motion (used when no plan overrides them)."""
    if mood == "action":
        pool = FOCUS_SFX if mo["radial"] >= 0.3 else ACTION_SFX
        kinds, w = zip(*[(k, wt) for k, wt in pool if k != avoid])
        kind = str(rng.choice(kinds, p=np.array(w) / sum(w)))
        hit = round(min(max(0.5, dur * 0.34), dur - 0.4), 2)
        cues = [{"type": "swish", "at": round(max(0.0, hit - 0.26), 2), "gain": 0.55},
                {"type": kind, "at": hit}]
        if (mo["radial"] >= 0.45 or mo["energy"] >= 0.16) and kind in ("impact", "heavy_impact"):
            cues.append({"type": "rumble", "at": round(hit + 0.1, 2), "gain": 0.45})
        return cues
    if mood == "dynamic":
        return [{"type": "whoosh", "at": round(dur * 0.12, 2), "gain": 0.4}]
    return []


def plan_panels(pages, size, style: dict, rtl: bool = True, panel_duration: float | None = None,
                speed_lines: str | None = None, establish: bool = False, seed: int = 0,
                transition: str | None = None, min_area: float = 0.015, debug_dir: Path | None = None,
                total_duration: float | None = None, animated: bool = False, sfx: bool = True) -> list[dict]:
    """Detect, order and describe every panel. Returns JSON-friendly entries (plus a private
    ``_page`` image). Entries carry duration, transition, mood, focus, motion prompt and SFX."""
    from scripts.renderer import log
    mg = style["manga"]
    hold = float(panel_duration or mg.get("panel_hold", 2.4))
    sl_mode = speed_lines or mg.get("speed_lines", "auto")
    sens = 0.16 / max(float(mg.get("action_threshold", 0.16)), 1e-3)
    sens = min(max(sens, 0.6), 1.4)
    rng = np.random.default_rng(seed + 4242)
    last_hit = None

    plan: list[dict] = []
    for pi, path in enumerate(pages):
        page = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        boxes = detect_panels(page, rtl=rtl, min_area=min_area)
        if debug_dir:
            Path(debug_dir).mkdir(parents=True, exist_ok=True)
            debug_panels(page, boxes).save(Path(debug_dir) / f"{Path(path).stem}_panels.png")
        log(f"  page {pi + 1}/{len(pages)} ({Path(path).name}): {len(boxes)} panel(s)")
        if establish and len(boxes) > 1:
            plan.append(dict(id=f"page{pi + 1}", page=str(Path(path).resolve()), page_index=pi, box=None,
                             establish=True, duration=1.8, transition="whip" if plan else "cut", transition_duration=0.35,
                             mood="calm", energy=0.0, focus=[0.5, 0.5], animate=False, speed_lines=False,
                             sfx=[{"type": "paper", "at": 0.0}] if (plan and sfx) else [],
                             ambience=[], _page=page))
        page_area = page.width * page.height
        for bi, (x0, y0, x1, y1) in enumerate(boxes):
            crop = page.crop((x0, y0, x1, y1))
            focus, _ = analyze_panel(crop)
            mo = panel_motion(crop)
            mood = _mood(mo, sens)
            area = (x1 - x0) * (y1 - y0) / page_area
            dur = hold * (0.8 + min(area, 0.5) * 0.8)
            if animated:
                dur = min(max(dur * 1.3, 3.6), 5.0)
            page_turn = bi == 0 and pi > 0 and not establish
            if not plan:
                tr, td = "cut", 0.0
            elif page_turn:
                tr, td = "whip", 0.35
            elif transition:
                tr, td = transition, 0.35
            elif mood == "calm" and plan[-1].get("mood") == "calm":
                tr, td = "crossfade", 0.3
            else:
                tr, td = "cut", 0.0
            cues = auto_sfx(mood, dur, mo, rng, last_hit) if sfx else []
            if mood == "action" and cues:
                last_hit = cues[1]["type"]
            if page_turn and sfx:
                cues.insert(0, {"type": "paper", "at": 0.0})
            lum = float(np.asarray(crop.convert("L").resize((64, 64))).mean()) / 255
            amb = ([{"type": "rumble", "gain": 0.14}] if lum < 0.33 else [{"type": "wind", "gain": 0.16}]) \
                if sfx else []
            plan.append(dict(
                id=f"p{pi + 1}-{bi + 1}", page=str(Path(path).resolve()), page_index=pi,
                box=[int(x0), int(y0), int(x1), int(y1)], duration=round(dur, 2), transition=tr,
                transition_duration=td, mood=mood, energy=mo["energy"], radial=mo["radial"],
                focus=[round(focus[0], 3), round(focus[1], 3)], animate=True,
                speed_lines=sl_mode == "always" or (sl_mode == "auto" and mood == "action"),
                motion_prompt="", camera_prompt="", sfx=cues, ambience=amb, _page=page))

    if total_duration:
        overlap = sum(min(p["transition_duration"], p["duration"] * 0.5) for p in plan[1:]
                      if p["transition"] != "cut")
        k = (float(total_duration) + overlap) / max(sum(p["duration"] for p in plan), 1e-6)
        for p in plan:
            p["duration"] = round(max(0.6, p["duration"] * k), 2)
            for c in p["sfx"]:
                c["at"] = round(float(c["at"]) * k, 2)
        log(f"  panel timing scaled x{k:.2f} to fit {total_duration:.1f}s")
    return plan


def save_plan(plan: list[dict], path, meta: dict | None = None) -> Path:
    """Write the plan JSON plus one PNG per panel (``<plan>_panels/``) for review and editing."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdir = path.with_name(path.stem + "_panels")
    pdir.mkdir(parents=True, exist_ok=True)
    entries = []
    for p in plan:
        e = {k: v for k, v in p.items() if not k.startswith("_")}
        img = p["_page"] if p["box"] is None else p["_page"].crop(tuple(p["box"]))
        ip = pdir / f"{p['id']}.png"
        img.save(ip)
        e["image"] = str(ip.resolve())
        entries.append(e)
    doc = {"version": 1, **(meta or {}), "panels": entries}
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_plan(path) -> tuple[list[dict], dict]:
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    pages: dict[str, Image.Image] = {}
    plan = []
    for i, e in enumerate(doc.get("panels", [])):
        e = dict(e)
        e.setdefault("id", f"panel{i + 1}")
        e.setdefault("duration", 3.0)
        e.setdefault("transition", "cut" if i == 0 else "crossfade")
        e.setdefault("transition_duration", 0.3)
        e.setdefault("mood", "calm")
        e.setdefault("focus", [0.5, 0.45])
        e.setdefault("animate", True)
        e.setdefault("speed_lines", e["mood"] == "action")
        e.setdefault("sfx", [])
        e.setdefault("ambience", [])
        src = e.get("page")
        if src and not Path(src).is_absolute():
            src = str((path.parent / src).resolve())
        if src and Path(src).is_file():
            if src not in pages:
                pages[src] = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
            e["_page"] = pages[src]
        elif e.get("image") and Path(e["image"]).is_file():
            e["_page"] = ImageOps.exif_transpose(Image.open(e["image"])).convert("RGB")
            e["box"] = None
        else:
            raise FileNotFoundError(f"Plan panel '{e['id']}': page/image not found ({src or e.get('image')})")
        if e.get("box") is not None:
            e["box"] = [int(v) for v in e["box"]]
        e["sfx"] = [c if isinstance(c, dict) else {"type": str(c), "at": 0.0} for c in e["sfx"]]
        e["ambience"] = [a if isinstance(a, dict) else {"type": str(a)} for a in e["ambience"]]
        plan.append(e)
    if not plan:
        raise ValueError(f"Plan {path} has no panels")
    meta = {k: v for k, v in doc.items() if k != "panels"}
    return plan, meta


def _panel_image(p: dict) -> Image.Image:
    return p["_page"] if p.get("box") is None else p["_page"].crop(tuple(p["box"]))


# ----------------------------------------------------------------------------- building
def build_clips(plan: list[dict], size, engine: StyleEngine, fps: int = 24, rtl: bool = True, seed: int = 0,
                animator=None, boil: float = 1.0, fx_intensity: float = 1.0, max_cost: float | None = None):
    """Turn a plan into Clips. Panels go through the cloud animator when one is given (cached,
    parallel); anything not animated gets the offline treatment: camera move, speed lines and
    hand-drawn line boil. Every clip gets impact frames / shake synced to its SFX cues.

    Returns (clips, stats)."""
    from scripts.manga_fx import ImpactFX
    from scripts.renderer import VideoFileClip, log
    st = engine.style
    fz = float(st["manga"].get("focus_zoom", 1.15))
    stats = {"animated": 0, "offline": 0, "failed": 0}

    videos: dict[str, Path | None] = {}
    if animator is not None:
        from scripts.panel_animator import AnimJob, build_prompt, is_color, prepare_input
        jobs = []
        for n, p in enumerate(plan):
            if p.get("animate", True) and not p.get("establish"):
                panel = _panel_image(p)
                img = prepare_input(panel, size, tuple(p.get("focus", (0.5, 0.5))))
                prompt = build_prompt(p, is_color(panel), animator.color_mode)
                jobs.append(AnimJob(p["id"], img, prompt, max(5.0, math.ceil(float(p["duration"]))), seed + n))
        if jobs:
            est = animator.estimate(jobs)
            stats["estimated_cost_usd"] = est
            log(f"  cloud animation: {len(jobs)} panel(s), about ${est:.2f} for uncached clips")
            if max_cost is not None and est > max_cost:
                raise ValueError(f"Estimated animation cost ${est:.2f} is above --max-cost ${max_cost:.2f}. "
                                 f"Raise --max-cost, use a cheaper --anim-model, or render fewer panels.")
            videos = animator.animate(jobs)

    clips: list[Clip] = []
    for n, p in enumerate(plan):
        dur = float(p["duration"])
        cues = [dict(c) for c in p.get("sfx", [])]
        vid = videos.get(p["id"])
        render = None
        if vid:
            try:
                vc = VideoFileClip(vid, size, fps, max_seconds=dur + 1.0)
                dur = min(dur, vc.duration)
                render = vc.render
                stats["animated"] += 1
            except Exception as e:  # noqa: BLE001
                log(f"  [warn] could not decode animated clip for {p['id']}: {e}")
        elif p["id"] in videos:
            stats["failed"] += 1
        boil_amt = 0.0
        if render is None:
            render = _offline_render(p, size, engine, rtl, seed + n, dur, fz)
            boil_amt = boil
            stats["offline"] += 1
        for c in cues:
            c["at"] = min(max(0.0, float(c.get("at", 0.0))), max(0.0, dur - 0.1))
        fx = ImpactFX(render, size, cues, seed=seed + n, boil=boil_amt, intensity=fx_intensity)
        clips.append(Clip(dur, fx.render, p.get("transition", "cut"), float(p.get("transition_duration", 0.3)),
                          name=p["id"], sfx=cues, ambience=list(p.get("ambience", []))))
    return clips, stats


def _offline_render(p: dict, size, engine: StyleEngine, rtl: bool, seed: int, dur: float, fz: float):
    st = engine.style
    if p.get("establish"):
        src, _ = compose_panel(p["_page"], size, rtl)
        src = engine.grade(prepare_source(src, size, 1.1))
        return KenBurns(src, size, dur, "static", st, seed, parallax=0.0).render
    panel = _panel_image(p)
    focus = tuple(p.get("focus", (0.5, 0.45)))
    action = p.get("mood") == "action"
    src, motion = compose_panel(panel, size, rtl)
    if src is not panel:
        focus = (0.5, 0.5)
    src = engine.grade(prepare_source(src, size, fz + 0.05))
    path_ = None
    if motion == "zoom-in":
        path_ = CameraPath(1.0, fz, 0.5, 0.5, focus[0], focus[1], 0.0,
                           "ease_out" if action else st["motion"].get("ease", "ease_in_out"),
                           max(float(st["motion"].get("shake", 0)), 0.0025 if action else 0.0), motion)
    kb = KenBurns(src, size, dur, motion, st, seed, focus=focus, parallax=0.0, path=path_)
    if not p.get("speed_lines"):
        return kb.render
    lum = float(np.asarray(panel.convert("L")).mean()) / 255
    sl = SpeedLines(size, (0.5 + (focus[0] - 0.5) * 0.4, 0.5 + (focus[1] - 0.5) * 0.4), dark=lum > 0.45, seed=seed)

    def render(t, _kb=kb, _sl=sl, _d=dur):
        k = float(smoothstep(0.0, 0.35, t)) * (1 - 0.6 * float(smoothstep(_d * 0.6, _d, t)))
        return _sl.render(_kb.render(t), t, k * 0.85)
    return render

