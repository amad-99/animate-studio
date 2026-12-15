"""FFmpeg audio mixing: sound effects, optional voiceover, optional background music.

* The SFX track (rendered by ``scripts/sfx.py``) and the voiceover form the foreground.
* Voiceover is resampled to 48 kHz stereo, high-passed and padded to the video length.
* BGM loops for the whole video, fades in/out, sits low (default 0.22) and is ducked under the
  foreground with ``sidechaincompress`` so hits and narration stay clear.
* The mix is loudness-normalized (EBU R128, default -14 LUFS when SFX present, -1.5 dBTP).
* Native AI audio (e.g. Seedance) can be blended via ``native_audio=``.
* Output keeps the video stream untouched (``-c:v copy``) and encodes AAC 192k.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from scripts.renderer import find_ffmpeg, log

DEFAULT_LUFS = -14.0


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
           duck: bool, fade: float, normalize_flag: bool, lufs: float = DEFAULT_LUFS,
           native_volume: float = 0.85) -> str:
    """``inputs`` maps 'voice' / 'sfx' / 'bgm' / 'native' to FFmpeg input indices."""
    parts = []
    norm = ":normalize=0" if normalize_flag else ""
    fg = []
    if "voice" in inputs:
        parts.append(f"[{inputs['voice']}:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,"
                     f"volume={voice_volume:.3f},apad[vo]")
        fg.append("[vo]")
    if "sfx" in inputs:
        # Subtle sub-bass punch on the SFX bus
        parts.append(f"[{inputs['sfx']}:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"volume={sfx_volume:.3f},"
                     f"equalizer=f=60:t=q:w=1:g=2.5,apad[fx]")
        fg.append("[fx]")
    if "native" in inputs:
        parts.append(f"[{inputs['native']}:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"volume={native_volume:.3f},apad[nat]")
        fg.append("[nat]")
    if len(fg) > 1:
        joined = "".join(fg)
        parts.append(f"{joined}amix=inputs={len(fg)}:duration=first:dropout_transition=0{norm}"
                     f"{'' if normalize_flag else ',volume=2.0'}[fg]")
        fg = ["[fg]"]
    if "bgm" in inputs:
        fade = min(fade, duration / 3)
        parts.append(f"[{inputs['bgm']}:a]aresample=48000,aformat=channel_layouts=stereo,volume={bgm_volume:.3f},"
                     f"afade=t=in:d={min(1.0, duration / 4):.2f},"
                     f"afade=t=out:st={max(0.0, duration - fade):.2f}:d={fade:.2f}[bg]")
    need_loud = "sfx" in inputs or "native" in inputs
    tail = f",loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11" if need_loud else ""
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
              sfx=None, sfx_volume: float = 1.0, native_audio=None, native_volume: float = 0.85,
              lufs: float = DEFAULT_LUFS) -> Path:
    """Mux SFX, voiceover, native AI audio and/or BGM onto ``video_path``."""
    video_path, out_path = Path(video_path), Path(out_path)
    if not voiceover and not bgm and not sfx and not native_audio:
        return video_path
    ff = find_ffmpeg()
    if not ff:
        log("[warn] FFmpeg not found - skipping audio mixing.")
        return video_path
    for p in (voiceover, bgm, sfx, native_audio):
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
    if native_audio:
        inputs["native"] = len(inputs) + 1
        cmd += ["-i", str(native_audio)]
    if bgm:
        inputs["bgm"] = len(inputs) + 1
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
    last_err = ""
    for normalize_flag in (True, False):  # amix normalize=0 needs FFmpeg >= 4.4
        graph = _graph(inputs, duration, bgm_volume, voice_volume, sfx_volume, duck, fade_out,
                       normalize_flag, lufs=lufs, native_volume=native_volume)
        full = cmd + ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{duration:.3f}",
                      "-movflags", "+faststart", str(out_path)]
        r = subprocess.run(full, capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            return out_path
        last_err = r.stderr
    raise RuntimeError(f"Audio mixing failed:\n{last_err}")


def mix_cues_with_adelay(cues: list[dict], duration: float, out_wav: Path) -> Path | None:
    """Place file-based SFX at exact ms timestamps via adelay + amix."""
    ff = find_ffmpeg()
    if not ff or not cues:
        return None
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    parts = []
    labels = []
    for i, c in enumerate(cues):
        cmd += ["-i", str(c["path"])]
        ms = max(0, int(float(c["at"]) * 1000))
        gain = float(c.get("gain", 1.0))
        parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain:.3f},"
                     f"adelay={ms}|{ms},apad[s{i}]")
        labels.append(f"[s{i}]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:dropout_transition=0,"
                 f"atrim=0:{duration:.3f},loudnorm=I={DEFAULT_LUFS}:TP=-1.5:LRA=11[aout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[aout]", str(out_wav)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        log(f"[warn] adelay mix failed: {r.stderr[:200]}")
        return None
    return out_wav
