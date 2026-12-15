"""Export motion-arrow annotation frames for Luma / visual reference."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, TypedDict

from PIL import Image, ImageDraw

from scripts.renderer import load_font, log


class ArrowSpec(TypedDict, total=False):
    x0: float
    y0: float
    x1: float
    y1: float
    label: str


def _draw_arrow(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    color: tuple[int, int, int, int] = (255, 220, 40, 230),
    width: int = 4,
) -> None:
    draw.line((x0, y0, x1, y1), fill=color, width=width)
    angle = math.atan2(y1 - y0, x1 - x0)
    head = max(12, width * 4)
    for da in (2.6, -2.6):
        ax = x1 - head * math.cos(angle + da * 0.2)
        ay = y1 - head * math.sin(angle + da * 0.2)
        draw.line((x1, y1, ax, ay), fill=color, width=width)


def export_annotation_frame(
    image_path: str | Path,
    arrows: list[dict[str, Any]],
    out_path: str | Path,
) -> Path:
    """Draw motion arrows and optional labels on a copy of the source image."""
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    base = Image.open(src).convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = load_font(max(14, min(base.size) // 40))

    w, h = base.size
    for raw in arrows:
        a: ArrowSpec = raw  # type: ignore[assignment]
        x0 = float(a.get("x0", w * 0.3))
        y0 = float(a.get("y0", h * 0.5))
        x1 = float(a.get("x1", w * 0.7))
        y1 = float(a.get("y1", h * 0.5))
        _draw_arrow(draw, x0, y0, x1, y1)
        label = str(a.get("label", "")).strip()
        if label:
            tx, ty = x1 + 6, y1 - 6
            draw.text((tx + 1, ty + 1), label, fill=(0, 0, 0, 200), font=font)
            draw.text((tx, ty), label, fill=(255, 255, 255, 255), font=font)

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    composed.save(out)
    log(f"[annotation] exported {len(arrows)} arrow(s) → {out}")
    return out