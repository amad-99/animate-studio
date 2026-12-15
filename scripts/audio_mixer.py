"""FFmpeg audio mixing: sound effects, optional voiceover, optional background music.

* The SFX track (rendered by ``scripts/sfx.py``) and the voiceover form the foreground.
* Voiceover is resampled to 48 kHz stereo, high-passed and padded to the video length.
* BGM loops for the whole video, fades in/out, sits low (default 0.22) and is ducked under the
  foreground with ``sidechaincompress`` so hits and narration stay clear.
* The mix is loudness-normalized (EBU R128, -16 LUFS, -1.5 dBTP) when SFX are present.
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


def _graph(inputs: dict, duration: float, bgm_volume: float, voice_volume: float, sfx_volume: float,
           duck: bool, fade: float, normalize_flag: bool) -> str:
    """``inputs`` maps 'voice' / 'sfx' / 'bgm' to FFmpeg input indices."""
    parts = []
    norm = ":normalize=0" if normalize_flag else ""
    fg = []
    if "voice" in inputs:
        parts.append(f"[{inputs['voice']}:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,"
                     f"volume={voice_volume:.3f},apad[vo]")
        fg.append("[vo]")
    if "sfx" in inputs:
        parts.append(f"[{inputs['sfx']}:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"volume={sfx_volume:.3f},apad[fx]")
        fg.append("[fx]")
    if len(fg) == 2:
        parts.append(f"[vo][fx]amix=inputs=2:duration=first:dropout_transition=0{norm}"
                     f"{'' if normalize_flag else ',volume=2.0'}[fg]")
        fg = ["[fg]"]
    if "bgm" in inputs:
        fade = min(fade, duration / 3)
        parts.append(f"[{inputs['bgm']}:a]aresample=48000,aformat=channel_layouts=stereo,volume={bgm_volume:.3f},"
                     f"afade=t=in:d={min(1.0, duration / 4):.2f},"
                     f"afade=t=out:st={max(0.0, duration - fade):.2f}:d={fade:.2f}[bg]")
    tail = ",loudnorm=I=-16:TP=-1.5:LRA=11" if "sfx" in inputs else ""
    if fg and "bgm" in inputs:
        mix = f"amix=inputs=2:duration=first:dropout_transition=0{norm}" + ("" if normalize_flag else ",volume=2.0")
        if duck:
            parts.append(f"{fg[0]}asplit=2[fgmix][fgkey]")
            parts.append("[bg][fgkey]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=400[bgd]")
            parts.append(f"[fgmix][bgd]{mix}{tail}[aout]")
        else:
            parts.append(f"{fg[0]}[bg]{mix}{tail}[aout]")
    elif fg:
        parts.append(f"{fg[0]}anull{tail}[aout]")
    else:
        parts.append("[bg]anull[aout]")
    return ";".join(parts)


def mix_audio(video_path, out_path, voiceover=None, bgm=None, duration: float | None = None,
              bgm_volume: float = 0.22, voice_volume: float = 1.0, duck: bool = True, fade_out: float = 2.0,
              sfx=None, sfx_volume: float = 1.0) -> Path:
    """Mux SFX, voiceover and/or BGM onto ``video_path``. Returns ``out_path`` (or the input if no audio)."""
    video_path, out_path = Path(video_path), Path(out_path)
    if not voiceover and not bgm and not sfx:
        return video_path
    ff = find_ffmpeg()
    if not ff:
        log("[warn] FFmpeg not found - skipping audio mixing.")
        return video_path
    for p in (voiceover, bgm, sfx):
        if p and not Path(p).is_file():
            raise FileNotFoundError(f"Audio file not found: {p}")
    duration = duration or probe_duration(video_path) or 10.0
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path)]
    inputs = {}
    if voiceover:
        inputs["voice"] = len(inputs) + 1
        cmd += ["-i", str(voiceover)]
    if sfx:
        inputs["sfx"] = len(inputs) + 1
        cmd += ["-i", str(sfx)]
    if bgm:
        inputs["bgm"] = len(inputs) + 1
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
    last_err = ""
    for normalize_flag in (True, False):  # amix normalize=0 needs FFmpeg >= 4.4
        graph = _graph(inputs, duration, bgm_volume, voice_volume, sfx_volume, duck, fade_out, normalize_flag)
        full = cmd + ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{duration:.3f}",
                      "-movflags", "+faststart", str(out_path)]
        r = subprocess.run(full, capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            return out_path
        last_err = r.stderr
    raise RuntimeError(f"Audio mixing failed:\n{last_err}")
