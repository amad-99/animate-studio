"""Bootstrap free SFX/BGM library folders + manifest with download instructions.

Usage:
    python scripts/setup_free_audio.py
    python scripts/setup_free_audio.py --fetch   # uses FREESOUND_API_KEY if set
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.config import get_config


MANIFEST_SFX = {
    "_readme": (
        "Place CC0 / royalty-free MP3 or WAV files here, named by cue kind "
        "(heavy_punch.mp3, whoosh.wav, ...). Or run with --fetch and FREESOUND_API_KEY."
    ),
    "aliases": {
        "heavy_punch": "heavy_impact",
        "sword_clash": "clang",
        "anime_whoosh": "whoosh",
        "ground_shatter": "rumble",
        "lightning_crackle": "electric",
    },
    "sources": [
        "https://freesound.org/ — API previews (set FREESOUND_API_KEY)",
        "https://mixkit.co/free-sound-effects/ — Mixkit free SFX",
        "https://pixabay.com/sound-effects/ — Pixabay sound effects",
    ],
}

MANIFEST_BGM = {
    "_readme": (
        "Drop royalty-free battle / anime-opening loops here (mp3/wav). "
        "Point --bgm at a file, or set default_battle below."
    ),
    "default_battle": "",
    "sources": [
        "https://pixabay.com/music/search/battle/",
        "https://pixabay.com/music/search/anime/",
        "https://mixkit.co/free-stock-music/tag/action/",
        "https://mixkit.co/free-stock-music/tag/cinematic/",
    ],
}


def main(argv=None):
    p = argparse.ArgumentParser(description="Set up free SFX/BGM asset folders")
    p.add_argument("--fetch", action="store_true", help="download Freesound previews when key is set")
    args = p.parse_args(argv)
    cfg = get_config()
    cfg.ensure_dirs()
    sfx_m = cfg.assets_sfx / "manifest.json"
    bgm_m = cfg.assets_bgm / "manifest.json"
    if not sfx_m.is_file():
        sfx_m.write_text(json.dumps(MANIFEST_SFX, indent=2), encoding="utf-8")
    if not bgm_m.is_file():
        bgm_m.write_text(json.dumps(MANIFEST_BGM, indent=2), encoding="utf-8")
    print(f"SFX dir: {cfg.assets_sfx}")
    print(f"BGM dir: {cfg.assets_bgm}")
    if args.fetch:
        from scripts.sfx_fetcher import fetch_pack
        got = fetch_pack()
        print(json.dumps({"fetched": got}, indent=2))
    else:
        print("Run with --fetch after setting FREESOUND_API_KEY to pull preview SFX.")
        print("Or download manually from the URLs listed in the manifests.")


if __name__ == "__main__":
    main()
