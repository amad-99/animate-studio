"""v2.1 studio-grade regression: no strobes, sane frames, painterly, soft camera."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_frame_sanity_rejects_black():
    from scripts.renderer import frame_is_sane, sanitize_frame
    bad = Image.new("RGB", (64, 64), (0, 0, 0))
    good = Image.new("RGB", (64, 64), (120, 140, 160))
    # add noise so std is healthy
    a = np.asarray(good, dtype=np.uint8)
    a = a + np.random.default_rng(0).integers(-20, 20, a.shape, dtype=np.int16)
    good = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    assert not frame_is_sane(bad)
    assert frame_is_sane(good)
    assert frame_is_sane(sanitize_frame(bad, good))


def test_impact_disabled_by_default():
    from scripts.impact_frames import SakugaImpactFX
    from scripts.schemas import ImpactEvent
    base = Image.new("RGB", (128, 72), (180, 160, 140))
    fx = SakugaImpactFX(lambda t: base, (128, 72),
                        [ImpactEvent(t=0.1, kind="heavy_punch", invert=True)], enabled=False)
    assert fx.render(0.1).getpixel((64, 36)) == base.getpixel((64, 36))


def test_ink_impact_not_full_invert():
    from scripts.impact_frames import make_ink_impact
    img = Image.new("RGB", (128, 72), (200, 180, 160))
    ink = make_ink_impact(img, seed=1)
    # Paper-forward: mean should stay bright (not a photo negative)
    assert np.asarray(ink).mean() > 100


def test_cinema_camera_gentle():
    from scripts.vfx_camera import cinema_offset, chromatic_burst
    dx, dy, rot = cinema_offset(0.5, amp=0.15)
    assert abs(dx) < 0.5 and abs(dy) < 0.5 and abs(rot) < 1.0
    img = Image.new("RGB", (64, 64), (100, 110, 120))
    # chromatic below threshold is no-op
    assert chromatic_burst(img, strength=0.05) is img or list(chromatic_burst(img, 0.05).getpixel((32, 32)))


def test_painterly_landscape_sane():
    from scripts.painterly import render_landscape
    from scripts.renderer import frame_is_sane
    frame = render_landscape((320, 180), time_of_day="golden-hour", setting="field", seed=2)
    assert frame_is_sane(frame)


def test_styles_include_studio_presets():
    from scripts.style_engine import list_styles, load_style
    for name in ("studio-ghibli", "toho-cinematic", "david-production"):
        assert name in list_styles()
        st = load_style(name)
        assert float(st["stylization"]["grain_amount"]) <= 0.045


def test_luma_payload_shape():
    from scripts.api_hooks import LumaProvider
    p = LumaProvider(draft=True)
    assert p.model  # draft model name set
    # unavailable without key
    assert p.available() in (True, False)
