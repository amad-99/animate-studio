"""Unit tests for the sakuga pipeline (offline, no API keys required)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def action_page(tmp_path):
    page = Image.new("RGB", (800, 1100), (245, 242, 235))
    d = ImageDraw.Draw(page)
    rects = [(30, 30, 770, 380), (30, 410, 390, 760), (410, 410, 770, 760), (30, 790, 770, 1070)]
    for i, r in enumerate(rects):
        d.rectangle(r, fill=(220, 220, 220), outline=(0, 0, 0), width=4)
        if i == 0:
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            import math
            for a in range(0, 360, 10):
                d.line([(cx, cy), (cx + 300 * math.cos(math.radians(a)),
                                   cy + 300 * math.sin(math.radians(a)))], fill=(20, 20, 20), width=2)
        # speech bubble
        d.ellipse([r[0] + 40, r[1] + 30, r[0] + 180, r[1] + 120], fill=(255, 255, 255), outline=(0, 0, 0))
    path = tmp_path / "page.png"
    page.save(path)
    return path


def test_panel_extraction_rtl(action_page, tmp_path):
    from scripts.manga_extractor import extract_page, sort_reading_order
    entries = extract_page(action_page, tmp_path / "panels", rtl=True, aspect="16:9")
    assert len(entries) >= 2
    assert all(Path(e["image"]).is_file() for e in entries)


def test_bubble_mask_and_inpaint(action_page):
    from scripts.bubble_cleaner import detect_bubbles, inpaint_local
    img = Image.open(action_page).convert("RGB")
    bubbles = detect_bubbles(img)
    assert isinstance(bubbles, list)
    if bubbles:
        out = inpaint_local(img, bubbles[0]["mask"])
        assert out.size == img.size


def test_impact_and_hitstop():
    from scripts.impact_frames import SakugaImpactFX, hit_stop_window, make_impact_silhouette
    from scripts.schemas import ImpactEvent
    img = Image.new("RGB", (320, 180), (200, 180, 160))
    sil = make_impact_silhouette(img, seed=1)
    assert sil.size == img.size
    ev = ImpactEvent(t=0.5, kind="heavy_punch", hit_stop_frames=4)
    frozen, src = hit_stop_window(0.52, [ev], fps=24)
    assert frozen and abs(src - 0.5) < 1e-6
    fx = SakugaImpactFX(lambda t: img, (320, 180), [ev], fps=24)
    assert fx.render(0.5).size == (320, 180)


def test_choreographer_action_beats():
    from scripts.choreographer import expand_panel
    from scripts.schemas import MangaPanel
    panel = MangaPanel(id="p1", mood="action", radial=0.5, energy=0.2, duration=5.0)
    shots = expand_panel(panel, intensity="shonen")
    assert len(shots) >= 3
    assert any(s.impacts for s in shots)
    assert any(s.sfx for s in shots)


def test_model_router_offline_without_keys(monkeypatch):
    from scripts import config
    monkeypatch.delenv("FAL_KEY", raising=False)
    monkeypatch.delenv("ANIME_FAL_KEY", raising=False)
    monkeypatch.delenv("KLING_API_KEY", raising=False)
    monkeypatch.delenv("SEEDANCE_API_KEY", raising=False)
    config._CFG = None
    from scripts.model_router import pick_model
    from scripts.schemas import ShotSpec
    m = pick_model(ShotSpec(id="s1", role="impact", duration=2.0), draft=False)
    assert m == "offline"


def test_freesound_mock(monkeypatch, tmp_path):
    from scripts import sfx_fetcher

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({
                "results": [{
                    "id": 1,
                    "name": "punch",
                    "license": "CC0",
                    "username": "t",
                    "previews": {"preview-hq-mp3": "https://example.com/x.mp3"},
                }]
            }).encode()

    class BinResp(Resp):
        def read(self):
            return b"ID3fakeaudio" + b"\0" * 100

    def fake_urlopen(req, timeout=30):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        return BinResp() if "example.com" in url else Resp()

    monkeypatch.setattr(sfx_fetcher.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("FREESOUND_API_KEY", "test-token")
    from scripts import config
    config._CFG = None
    path = sfx_fetcher.fetch_sfx("heavy_punch", dest_dir=tmp_path)
    assert path is not None and path.is_file()


def test_offline_colorize():
    from scripts.colorizer import offline_colorize, is_grayscale
    g = Image.new("RGB", (64, 64), (128, 128, 128))
    assert is_grayscale(g)
    c = offline_colorize(g, "sakuga-jjk")
    assert c.mode == "RGB"
