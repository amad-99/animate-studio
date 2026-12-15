"""FFmpeg voiceover + subtle background-music mixing with sidechain ducking.

* Voiceover is resampled to 48 kHz stereo and padded with silence to the video length.
* BGM loops for the whole video, fades in/out, sits low (default 0.22) and is ducked under
  the voice with ``sidechaincompress`` so narration stays intelligible.
* Output keeps the video stream untouched (``-c:v copy``) and encodes AAC 192k.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from scripts.renderer import find_ffmpeg, log


def probe_duration(path) -> float | None:
    """Media duration in seconds, read from FFmpeg's banner (no ffprobe needed)."""
    ff = find_ffmpeg()
    if not ff:
        return None
    r = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       errors="replace", timeout=60)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def _graph(has_voice: bool, has_bgm: bool, duration: float, bgm_volume: float, voice_volume: float,
           duck: bool, fade: float, normalize_flag: bool) -> str:
    parts = []
    bi = 2 if has_voice else 1
    if has_voice:
        parts.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,"
                     f"volume={voice_volume:.3f},apad[vo]")
    if has_bgm:
        fade = min(fade, duration / 3)
        parts.append(f"[{bi}:a]aresample=48000,aformat=channel_layouts=stereo,volume={bgm_volume:.3f},"
                     f"afade=t=in:d={min(1.0, duration / 4):.2f},"
                     f"afade=t=out:st={max(0.0, duration - fade):.2f}:d={fade:.2f}[bg]")
    if has_voice and has_bgm:
        mix = "amix=inputs=2:duration=first:dropout_transition=0" + (":normalize=0" if normalize_flag else "")
        tail = "" if normalize_flag else ",volume=2.0"
        if duck:
            parts.append("[vo]asplit=2[vmix][vkey]")
            parts.append("[bg][vkey]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=400[bgd]")
            parts.append(f"[vmix][bgd]{mix}{tail}[aout]")
        else:
            parts.append(f"[vo][bg]{mix}{tail}[aout]")
    elif has_voice:
        parts.append("[vo]anull[aout]")
    else:
        parts.append("[bg]anull[aout]")
    return ";".join(parts)


def mix_audio(video_path, out_path, voiceover=None, bgm=None, duration: float | None = None,
              bgm_volume: float = 0.22, voice_volume: float = 1.0, duck: bool = True, fade_out: float = 2.0) -> Path:
    """Mux voiceover and/or BGM onto ``video_path``. Returns ``out_path`` (or the input if no audio)."""
    video_path, out_path = Path(video_path), Path(out_path)
    if not voiceover and not bgm:
        return video_path
    ff = find_ffmpeg()
    if not ff:
        log("[warn] FFmpeg not found - skipping audio mixing.")
        return video_path
    for p in (voiceover, bgm):
        if p and not Path(p).is_file():
            raise FileNotFoundError(f"Audio file not found: {p}")
    duration = duration or probe_duration(video_path) or 10.0
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path)]
    if voiceover:
        cmd += ["-i", str(voiceover)]
    if bgm:
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
    last_err = ""
    for normalize_flag in (True, False):  # amix normalize=0 needs FFmpeg >= 4.4
        graph = _graph(bool(voiceover), bool(bgm), duration, bgm_volume, voice_volume, duck, fade_out, normalize_flag)
        full = cmd + ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{duration:.3f}",
                      "-movflags", "+faststart", str(out_path)]
        r = subprocess.run(full, capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            return out_path
        last_err = r.stderr
    raise RuntimeError(f"Audio mixing failed:\n{last_err}")
