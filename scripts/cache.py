"""Deterministic hash-based asset cache under `.cache/`.

Caches expensive API video renders, colorized panels, and downloaded SFX so the
same inputs are never paid for or re-downloaded twice.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any

from scripts.config import get_config


def _digest(parts: list[bytes | str | int | float | None]) -> str:
    h = hashlib.sha256()
    for p in parts:
        if p is None:
            h.update(b"\0")
        elif isinstance(p, bytes):
            h.update(p)
        elif isinstance(p, (int, float)):
            h.update(repr(p).encode())
        else:
            h.update(str(p).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()[:24]


def file_digest(path: Path | str) -> str:
    path = Path(path)
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:24]


class AssetCache:
    """Namespace-scoped cache: ``.cache/<namespace>/<key>.{ext,json}``."""

    def __init__(self, namespace: str = "default", root: Path | None = None):
        cfg = get_config()
        self.root = Path(root or cfg.cache_dir) / namespace
        self.root.mkdir(parents=True, exist_ok=True)

    def key(self, *parts, file: Path | str | None = None) -> str:
        blob: list[Any] = list(parts)
        if file is not None:
            blob.append(file_digest(file))
            blob.append(str(Path(file).name))
        return _digest(blob)

    def path(self, key: str, ext: str) -> Path:
        ext = ext if ext.startswith(".") else f".{ext}"
        return self.root / f"{key}{ext}"

    def meta_path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    def get(self, key: str, ext: str) -> Path | None:
        p = self.path(key, ext)
        return p if p.is_file() and p.stat().st_size > 0 else None

    def put(self, key: str, src: Path | str, ext: str, meta: dict | None = None) -> Path:
        src = Path(src)
        dest = self.path(key, ext)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        info = {"key": key, "ext": ext, "created": time.time(), **(meta or {})}
        self.meta_path(key).write_text(json.dumps(info, indent=2), encoding="utf-8")
        return dest

    def put_bytes(self, key: str, data: bytes, ext: str, meta: dict | None = None) -> Path:
        dest = self.path(key, ext)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        info = {"key": key, "ext": ext, "created": time.time(), "bytes": len(data), **(meta or {})}
        self.meta_path(key).write_text(json.dumps(info, indent=2), encoding="utf-8")
        return dest

    def get_meta(self, key: str) -> dict | None:
        mp = self.meta_path(key)
        if not mp.is_file():
            return None
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
