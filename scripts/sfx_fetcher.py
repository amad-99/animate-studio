"""Freesound API v2 preview fetcher (token-only search + MP3/OGG preview download)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from scripts.cache import AssetCache
from scripts.config import get_config
from scripts.renderer import log

# Query tags mapped to pipeline cue kinds
SEARCH_QUERIES = {
    "heavy_punch": "punch hit impact",
    "heavy_impact": "heavy punch impact",
    "sword_clash": "sword clash metal",
    "clang": "sword clang metal",
    "anime_whoosh": "whoosh swoosh anime",
    "whoosh": "whoosh air",
    "explosion": "explosion boom",
    "lightning_crackle": "electric spark crackle",
    "electric": "electric zap",
    "ground_shatter": "rock debris crash",
    "rumble": "low rumble bass",
    "slash": "sword slash",
}


def search_freesound(query: str, token: str, page_size: int = 5) -> list[dict]:
    q = urllib.parse.urlencode({"query": query, "page_size": page_size, "fields": "id,name,previews,license,username",
                                "token": token})
    url = f"https://freesound.org/apiv2/search/text/?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "anime-motion-studio/2.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return data.get("results", [])


def download_preview(result: dict, dest: Path) -> Path | None:
    previews = result.get("previews") or {}
    url = previews.get("preview-hq-mp3") or previews.get("preview-lq-mp3") or previews.get("preview-hq-ogg")
    if not url:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "anime-motion-studio/2.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dest.write_bytes(r.read())
    meta = {"id": result.get("id"), "name": result.get("name"), "license": result.get("license"),
            "username": result.get("username"), "url": url}
    dest.with_suffix(dest.suffix + ".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return dest


def fetch_sfx(kind: str, dest_dir: Path | None = None) -> Path | None:
    """Search + download one preview for ``kind``. Cached under `.cache/freesound/`."""
    cfg = get_config()
    token = cfg.freesound_api_key
    if not token:
        log("[sfx] FREESOUND_API_KEY not set — skipping download")
        return None
    cache = AssetCache("freesound")
    key = cache.key(kind, "v1")
    hit = cache.get(key, ".mp3")
    if hit:
        return hit
    query = SEARCH_QUERIES.get(kind, kind.replace("_", " "))
    try:
        results = search_freesound(query, token)
    except Exception as e:  # noqa: BLE001
        log(f"[sfx] Freesound search failed: {e}")
        return None
    if not results:
        return None
    dest_dir = Path(dest_dir or cfg.assets_sfx)
    dest = dest_dir / f"{kind}_{results[0].get('id', 'x')}.mp3"
    try:
        path = download_preview(results[0], dest)
    except Exception as e:  # noqa: BLE001
        log(f"[sfx] download failed: {e}")
        return None
    if path:
        cache.put(key, path, ".mp3", {"kind": kind, "query": query})
    return path


def fetch_pack(kinds: list[str] | None = None) -> dict[str, str]:
    kinds = kinds or list(SEARCH_QUERIES.keys())
    out = {}
    for k in kinds:
        p = fetch_sfx(k)
        if p:
            out[k] = str(p.resolve())
    return out
