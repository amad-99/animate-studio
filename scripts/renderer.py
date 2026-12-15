"""Orchestrates clips -> timeline -> frames -> FFmpeg MP4 (H.264, yuv420p).

Frames are streamed straight into FFmpeg's stdin as raw RGB, so memory stays flat no
matter how long the video is. Without FFmpeg, a reduced animated GIF is written instead.
"""
from __future__ import annotations

import atexit
import bisect
import os
import shutil
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scripts.atmosphere import transition


# ----------------------------------------------------------------------------- ffmpeg discovery
@lru_cache(maxsize=1)
def find_ffmpeg() -> Optional[str]:
    """FFmpeg from $ANIME_FFMPEG / $FFMPEG_BINARY, then PATH, then the imageio-ffmpeg wheel."""
    for var in ("ANIME_FFMPEG", "FFMPEG_BINARY", "IMAGEIO_FFMPEG_EXE"):
        p = os.environ.get(var)
        if p and Path(p).is_file():
            return p
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg  # type: ignore
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and Path(p).is_file():
            return p
    except Exception:
        pass
    return None


@lru_cache(maxsize=8)
def ffmpeg_has_encoder(name: str) -> bool:
    ff = find_ffmpeg()
    if not ff:
        return False
    try:
        out = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return False
    return any(line.split()[1:2] == [name] for line in out.splitlines() if line.strip())


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ----------------------------------------------------------------------------- fonts & captions
_FONT_CANDIDATES = [
    "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "arial.ttf", "DejaVuSans.ttf",
]


@lru_cache(maxsize=16)
def load_font(px: int):
    for c in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(c, px)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


class CaptionTrack:
    """Timed subtitles burned into frames with a soft fade and an outline."""

    def __init__(self, cues, size, style: dict | None = None):
        self.cues = [(float(s), float(e), str(t)) for s, e, t in cues if t]
        self.w, self.h = size
        cap = (style or {}).get("captions", {})
        self.px = max(12, int(cap.get("font_size", 0.045) * self.h))
        self.color = tuple(cap.get("color", [255, 255, 255]))
        self.stroke = tuple(cap.get("stroke", [0, 0, 0]))
        self.font = load_font(self.px)

    def _wrap(self, draw, text):
        max_w = self.w * 0.84
        avg = max(1.0, draw.textlength("abcdefghij", font=self.font) / 10)
        lines = []
        for para in text.splitlines() or [text]:
            lines += textwrap.wrap(para, width=max(8, int(max_w / avg))) or [""]
        return lines[:3]

    def draw(self, frame: Image.Image, t: float) -> Image.Image:
        for s, e, text in self.cues:
            if s <= t <= e:
                fade = min(1.0, (t - s) / 0.3, (e - t) / 0.3)
                return self._draw(frame, text, max(0.0, fade))
        return frame

    def _draw(self, frame, text, alpha):
        overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        lines = self._wrap(d, text)
        lh = int(self.px * 1.25)
        y = self.h - int(self.h * 0.07) - lh * len(lines)
        sw = max(2, self.px // 12)
        a = int(255 * alpha)
        for line in lines:
            tw = d.textlength(line, font=self.font)
            d.text(((self.w - tw) / 2, y), line, font=self.font, fill=(*self.color, a),
                   stroke_width=sw, stroke_fill=(*self.stroke, a))
            y += lh
        return Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")


# ----------------------------------------------------------------------------- clips & timeline
@dataclass
class Clip:
    duration: float
    render: Callable[[float], Image.Image]          # local time (s) -> RGB frame at output size
    transition: str = "crossfade"                   # transition *into* this clip
    transition_duration: float = 0.6
    caption: Optional[str] = None
    name: str = ""
    sfx: list = field(default_factory=list)         # [{type, at (clip-local s), gain?, pan?}]
    ambience: list = field(default_factory=list)    # [{type, gain?}] for the whole clip
    _td: float = field(default=0.0, repr=False)


class Timeline:
    def __init__(self, clips: list[Clip]):
        if not clips:
            raise ValueError("Timeline needs at least one clip")
        self.clips = clips
        self.starts: list[float] = []
        t = 0.0
        for i, c in enumerate(clips):
            c._td = 0.0
            if i > 0 and c.transition != "cut":
                c._td = max(0.0, min(c.transition_duration, clips[i - 1].duration * 0.5, c.duration * 0.5))
                t -= c._td
            self.starts.append(t)
            t += c.duration
        self.total = t

    def caption_cues(self):
        cues = []
        for c, s in zip(self.clips, self.starts):
            if c.caption:
                cues.append((s + c._td * 0.5 + 0.15, s + c.duration - 0.2, c.caption))
        return cues

    def frame(self, T: float) -> Image.Image:
        i = max(0, bisect.bisect_right(self.starts, T) - 1)
        c = self.clips[i]
        local = T - self.starts[i]
        if i > 0 and c._td > 0 and local < c._td:
            prev = self.clips[i - 1]
            a = prev.render(min(T - self.starts[i - 1], prev.duration))
            b = c.render(local)
            return transition(c.transition, a, b, local / c._td)
        return c.render(min(local, c.duration))


# ----------------------------------------------------------------------------- writers
class FFmpegWriter:
    def __init__(self, path: Path, size, fps: int, crf: int = 18, preset: str = "medium"):
        ff = find_ffmpeg()
        w, h = size
        codec = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high"] \
            if ffmpeg_has_encoder("libx264") else ["-c:v", "mpeg4", "-q:v", "3"]
        if codec[1] != "libx264":
            log("[warn] FFmpeg has no libx264 encoder; falling back to MPEG-4 Part 2.")
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
               "-an", *codec, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        self.path = path

    def write(self, img: Image.Image):
        try:
            self.proc.stdin.write(img.convert("RGB").tobytes())
        except (BrokenPipeError, OSError):
            err = self.proc.stderr.read().decode(errors="replace")
            raise RuntimeError(f"FFmpeg stopped accepting frames:\n{err}")

    def close(self) -> Path:
        self.proc.stdin.close()
        err = self.proc.stderr.read().decode(errors="replace")
        if self.proc.wait() != 0:
            raise RuntimeError(f"FFmpeg encoding failed:\n{err}")
        return self.path


class GifWriter:
    """Fallback when FFmpeg is missing: half-size, 12 fps animated GIF."""

    def __init__(self, path: Path, size, fps: int):
        self.path = path.with_suffix(".gif")
        self.size = (max(2, size[0] // 2), max(2, size[1] // 2))
        self.step = max(1, round(fps / 12))
        self.fps = fps / self.step
        self.frames: list[Image.Image] = []
        self.i = 0

    def write(self, img: Image.Image):
        if self.i % self.step == 0:
            self.frames.append(img.resize(self.size, Image.BILINEAR).convert("P", palette=Image.ADAPTIVE))
        self.i += 1

    def close(self) -> Path:
        self.frames[0].save(self.path, save_all=True, append_images=self.frames[1:],
                            duration=int(1000 / self.fps), loop=0, optimize=False)
        return self.path


def even(n: int) -> int:
    return max(2, int(n) // 2 * 2)


def frame_is_sane(img: Image.Image) -> bool:
    """Reject all-black, all-white, or NaN/corrupted frames before encoding."""
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    if not np.isfinite(a).all():
        return False
    mean = float(a.mean())
    std = float(a.std())
    if mean < 2.0 or mean > 253.0:  # near solid black/white
        return False
    if std < 1.5:  # flat garbage
        return False
    return True


def sanitize_frame(img: Image.Image, fallback: Image.Image | None = None) -> Image.Image:
    if frame_is_sane(img):
        return img
    if fallback is not None and frame_is_sane(fallback):
        return fallback
    # Soft paper fallback rather than encoding corruption
    return Image.new("RGB", img.size, (236, 232, 224))


def encode(timeline: Timeline, out_path, size, fps: int = 24,
           post: Optional[Callable[[Image.Image, int, float], Image.Image]] = None,
           crf: int = 18, preset: str = "medium", quiet: bool = False) -> Path:
    """Render every frame of ``timeline`` and encode it. Returns the written file path."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = (even(size[0]), even(size[1]))
    n = max(1, round(timeline.total * fps))
    if find_ffmpeg():
        writer = FFmpegWriter(out_path, size, fps, crf, preset)
    else:
        log("[warn] FFmpeg not found - writing an animated GIF preview instead of MP4. "
            "Install FFmpeg (see README) for full-quality MP4 output.")
        writer = GifWriter(out_path, size, fps)
    last_pct = -1
    last_good = None
    bad = 0
    try:
        for i in range(n):
            T = i / fps
            img = timeline.frame(T)
            if img.size != size:
                img = img.resize(size, Image.BICUBIC)
            if post:
                img = post(img, i, T)
            if not frame_is_sane(img):
                bad += 1
                img = sanitize_frame(img, last_good)
            else:
                last_good = img
            writer.write(img)
            pct = int((i + 1) * 100 / n) // 10 * 10
            if not quiet and pct != last_pct:
                log(f"  rendering {pct:3d}%  ({i + 1}/{n} frames)")
                last_pct = pct
        if bad and not quiet:
            log(f"  [guard] replaced {bad} corrupted/blank frame(s)")
    except BaseException:
        if isinstance(writer, FFmpegWriter):
            try:
                writer.proc.kill()
            except Exception:
                pass
        raise
    return writer.close()


# ----------------------------------------------------------------------------- video clips
_TEMP_FILES: list[Path] = []


@atexit.register
def _cleanup_temp():
    for p in _TEMP_FILES:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


class VideoFileClip:
    """Decode an existing video (e.g. an AI-animated panel) into a Clip-compatible renderer.

    Frames are decoded once to a temporary raw file and memory-mapped, so many clips can be
    used in one render without holding them all in RAM."""

    def __init__(self, path, size, fps: int, max_seconds: float = 30.0, speed: float = 1.0):
        import tempfile
        ff = find_ffmpeg()
        if not ff:
            raise RuntimeError("FFmpeg is required to read video clips")
        w, h = size
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
        if abs(speed - 1.0) > 1e-3:
            vf += f",setpts=PTS/{speed:.4f}"
        vf += f",fps={fps}"
        fd, raw = tempfile.mkstemp(suffix=".rgb", prefix="anime_clip_")
        os.close(fd)
        raw_p = Path(raw)
        _TEMP_FILES.append(raw_p)
        cmd = [ff, "-v", "error", "-y", "-i", str(path), "-t", str(max_seconds), "-vf", vf,
               "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw_p)]
        subprocess.run(cmd, capture_output=True, check=True, timeout=900)
        fsz = w * h * 3
        count = raw_p.stat().st_size // fsz
        if count == 0:
            raise RuntimeError(f"No frames decoded from {path}")
        self.frames = np.memmap(raw_p, dtype=np.uint8, mode="r", shape=(count, h, w, 3))
        self.size, self.fps = (w, h), fps
        self.duration = count / fps

    def render(self, t: float) -> Image.Image:
        i = min(len(self.frames) - 1, max(0, int(t * self.fps)))
        return Image.fromarray(np.asarray(self.frames[i]))


def conform_fps(src, dest, fps: int = 24, on_twos: bool = False) -> Path:
    """Conform AI video (often 30fps) to 24fps anime cadence; optional step to 12fps (on 2s)."""
    src, dest = Path(src), Path(dest)
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg required for frame-rate conforming")
    dest.parent.mkdir(parents=True, exist_ok=True)
    target = 12 if on_twos else fps
    # fps filter + optional framestep feel via minterpolate-less nearest
    vf = f"fps={target}"
    if on_twos:
        # Hold each frame for 2 ticks when played back at 24
        vf = f"fps=12,fps={fps}"
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
           "-an", "-movflags", "+faststart", str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"conform_fps failed: {r.stderr}")
    return dest


def concat_videos(parts, out_path, quiet: bool = False) -> Path:
    """Stitch MP4 scene chunks with FFmpeg concat demuxer (stream copy when possible)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    paths = [Path(p) for p in parts if p and Path(p).is_file()]
    if not paths:
        raise ValueError("concat_videos: no input parts")
    if len(paths) == 1:
        if paths[0].resolve() != out_path.resolve():
            out_path.write_bytes(paths[0].read_bytes())
        return out_path
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg required to stitch scene chunks")
    lst = out_path.with_suffix(".concat.txt")
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in paths), encoding="utf-8")
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
           "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out_path)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=600)
    if r.returncode != 0:
        # Re-encode fallback
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
               "-i", str(lst), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=1200)
        if r.returncode != 0:
            raise RuntimeError(f"concat_videos failed: {r.stderr[-400:]}")
    if not quiet:
        log(f"  stitched {len(paths)} scene chunk(s) → {out_path.name}")
    lst.unlink(missing_ok=True)
    return out_path


def extract_native_audio(src, dest) -> Path | None:
    """Pull the audio stream from a native-audio AI clip (e.g. Seedance)."""
    src, dest = Path(src), Path(dest)
    ff = find_ffmpeg()
    if not ff:
        return None
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120)
    if r.returncode != 0 or not dest.is_file() or dest.stat().st_size < 64:
        return None
    return dest
