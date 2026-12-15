"""Extract representative keyframe PNGs from video via FFmpeg."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from scripts.renderer import find_ffmpeg, log


def _probe_duration(video_path: Path) -> float:
    probe = shutil.which("ffprobe")
    if not probe:
        return 10.0
    cmd = [
        probe,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json",
        str(video_path),
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        data = json.loads(out.stdout or "{}")
        d = float(data.get("format", {}).get("duration", 0) or 0)
        return d if d > 0 else 10.0
    except Exception:
        return 10.0


def extract_keyframes(
    video_path: str | Path,
    out_dir: str | Path,
    count: int = 6,
) -> list[Path]:
    """Write ``count`` evenly spaced PNG keyframes; return their paths."""
    src = Path(video_path)
    if not src.is_file():
        raise FileNotFoundError(f"Video not found: {src}")
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)

    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg not found (set ANIME_FFMPEG or install imageio-ffmpeg)")

    duration = _probe_duration(src)
    count = max(1, int(count))
    if count == 1:
        stamps = [duration * 0.5]
    else:
        stamps = [(i + 0.5) * duration / count for i in range(count)]

    paths: list[Path] = []
    for i, t in enumerate(stamps):
        out = dest / f"keyframe_{i:03d}.png"
        cmd = [
            ff, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{t:.3f}",
            "-i", str(src),
            "-frames:v", "1",
            "-f", "image2",
            str(out),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            log(f"[frame_inspector] extract failed at t={t:.2f}: {(proc.stderr or '')[-200:]}")
            continue
        if out.is_file():
            paths.append(out.resolve())

    log(f"[frame_inspector] wrote {len(paths)}/{count} keyframes → {dest}")
    return paths