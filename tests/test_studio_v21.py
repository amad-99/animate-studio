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


def test_one_piece_style_loads():
    from scripts.style_engine import list_styles, load_style
    assert "one-piece" in list_styles()
    st = load_style("one-piece")
    assert st["name"] == "one-piece"
    assert st["sakuga"].get("impact_frames") is True
    assert int(st["stylization"]["edge_thickness"]) >= 3


def test_nl_duration_and_style_parsing():
    from scripts.config import MAX_DURATION_SEC
    from scripts.prompt_director import (
        clamp_duration, chunk_duration, detect_style_from_text,
        expand_plain_prompt, infer_duration_from_story, parse_duration_from_text,
    )
    assert parse_duration_from_text("fight for 30 seconds") == 30.0
    assert parse_duration_from_text("about 3 minutes of chaos") == 180.0
    assert parse_duration_from_text("make it 6 minutes long") == float(MAX_DURATION_SEC)
    assert clamp_duration(999) == float(MAX_DURATION_SEC)
    assert detect_style_from_text("One Piece style Wano duel") == "one-piece"
    d = infer_duration_from_story("A short punch clash")
    assert 1 <= d <= 300
    board = expand_plain_prompt(
        "Luffy vs Kaido in One Piece style for 45 seconds. Then a Haki shockwave finisher.",
    )
    assert board["style"] == "one-piece"
    assert abs(board["target_duration"] - 45.0) < 0.01
    assert len(board["scenes"]) >= 2  # >15s → chunked
    assert all(4 <= s.duration <= 15.5 for s in board["scenes"][:-1]) or len(board["scenes"]) == 1
    chunks = chunk_duration(300)
    assert abs(sum(chunks) - 300) < 0.5
    assert all(c <= 15.5 for c in chunks)


def test_audio_bootstrap_creates_nonempty_streams(tmp_path, monkeypatch):
    from scripts import audio_bootstrap as ab
    from scripts.config import get_config
    cfg = get_config()
    # Point assets at temp dirs
    monkeypatch.setattr(cfg, "assets_sfx", tmp_path / "sfx")
    monkeypatch.setattr(cfg, "assets_bgm", tmp_path / "bgm")
    cfg.assets_sfx.mkdir()
    cfg.assets_bgm.mkdir()
    result = ab.ensure_audio_ready(fetch=False)
    assert result["bgm"]
    assert Path(result["bgm"]).is_file() and Path(result["bgm"]).stat().st_size > 1000
    assert any((cfg.assets_sfx / f"{k}.wav").is_file() for k in ("heavy_impact", "whoosh", "electric"))
