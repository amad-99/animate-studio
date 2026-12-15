"""Zero-touch audio: ensure BGM/SFX files exist (fetch or synthesize) before every render."""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

import numpy as np

from scripts.config import get_config
from scripts.renderer import log

REQUIRED_SFX = [
    "heavy_impact", "whoosh", "clang", "explosion", "rumble", "electric",
    "swish", "impact", "slash",
]


def _write_wav_mono(path: Path, samples: np.ndarray, sr: int = 48000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    x = np.clip(samples, -1.0, 1.0)
    stereo = np.column_stack([x, x]) if x.ndim == 1 else x
    pcm = (stereo * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


def synthesize_sfx_file(kind: str, dest: Path) -> Path:
    from scripts import sfx as S
    rng = np.random.default_rng(abs(hash(kind)) % (2**32))
    try:
        buf = S.make(kind if kind in S.SOUNDS else "heavy_impact", rng)
    except Exception:
        buf = S.make("impact", rng)
    mono = np.asarray(buf, dtype=np.float64)
    if mono.ndim == 2:
        mono = mono.mean(axis=1)
    return _write_wav_mono(dest, mono)


def synthesize_battle_bgm(dest: Path, seconds: float = 32.0, sr: int = 48000) -> Path:
    """Simple looping battle bed (drums + low brass-ish tones) — no external deps."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(42)
    # Kick pulse every 0.5s
    kick = np.zeros(n)
    for i in range(0, n, int(0.5 * sr)):
        env = np.exp(-np.arange(min(int(0.12 * sr), n - i)) / (0.04 * sr))
        kick[i:i + len(env)] += env * 0.9
    # Noise hats
    hats = rng.standard_normal(n) * 0.04
    hats *= (np.sin(2 * math.pi * 4 * t) > 0).astype(float)
    # Bass drone
    bass = 0.22 * np.sin(2 * math.pi * 55 * t) + 0.12 * np.sin(2 * math.pi * 82.5 * t)
    # Bright stab
    stab = 0.08 * np.sin(2 * math.pi * 220 * t) * (np.sin(2 * math.pi * 2 * t) > 0.7)
    mix = kick * 0.55 + hats + bass + stab
    # Fade ends for seamless loop crossfade
    fade = int(0.5 * sr)
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    peak = np.max(np.abs(mix)) + 1e-9
    return _write_wav_mono(dest, mix / peak * 0.85, sr=sr)


def audio_files_missing() -> dict[str, list[str]]:
    cfg = get_config()
    cfg.ensure_dirs()
    missing_sfx = []
    for kind in REQUIRED_SFX:
        if not any((cfg.assets_sfx / f"{kind}{ext}").is_file() for ext in (".wav", ".mp3", ".ogg")):
            # alias resolution via manifest
            man = cfg.assets_sfx / "manifest.json"
            alias = None
            if man.is_file():
                data = json.loads(man.read_text(encoding="utf-8"))
                alias = (data.get("aliases") or {}).get(kind)
            if alias and any((cfg.assets_sfx / f"{alias}{ext}").is_file() for ext in (".wav", ".mp3", ".ogg")):
                continue
            missing_sfx.append(kind)
    missing_bgm = []
    man_b = cfg.assets_bgm / "manifest.json"
    default = ""
    if man_b.is_file():
        default = (json.loads(man_b.read_text(encoding="utf-8")).get("default_battle") or "").strip()
    if default and (cfg.assets_bgm / default).is_file():
        pass
    elif not any(cfg.assets_bgm.glob("*.wav")) and not any(cfg.assets_bgm.glob("*.mp3")):
        missing_bgm.append("default_battle.wav")
    return {"sfx": missing_sfx, "bgm": missing_bgm}


def ensure_audio_ready(fetch: bool = True) -> dict:
    """Fetch Freesound when possible; always synthesize any remaining gaps. Silent/safe."""
    cfg = get_config()
    cfg.ensure_dirs()
    # Ensure manifests exist
    try:
        from scripts import setup_free_audio as sfa
        sfx_m = cfg.assets_sfx / "manifest.json"
        bgm_m = cfg.assets_bgm / "manifest.json"
        if not sfx_m.is_file():
            sfx_m.write_text(json.dumps(sfa.MANIFEST_SFX, indent=2), encoding="utf-8")
        if not bgm_m.is_file():
            bgm_m.write_text(json.dumps(sfa.MANIFEST_BGM, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    fetched = {}
    if fetch and cfg.freesound_api_key:
        try:
            from scripts.sfx_fetcher import fetch_pack
            fetched = fetch_pack(REQUIRED_SFX) or {}
            log(f"[audio] Freesound fetched {len(fetched)} cue(s)")
        except Exception as e:  # noqa: BLE001
            log(f"[audio] Freesound skip: {e}")

    missing = audio_files_missing()
    synth = []
    for kind in missing["sfx"]:
        dest = cfg.assets_sfx / f"{kind}.wav"
        try:
            synthesize_sfx_file(kind, dest)
            synth.append(str(dest.name))
        except Exception as e:  # noqa: BLE001
            log(f"[audio] synth {kind} failed: {e}")

    bgm_path = None
    bgm_files = list(cfg.assets_bgm.glob("*.wav")) + list(cfg.assets_bgm.glob("*.mp3"))
    if not bgm_files:
        bgm_path = synthesize_battle_bgm(cfg.assets_bgm / "default_battle.wav")
        synth.append("default_battle.wav")
        # Update manifest default
        man = cfg.assets_bgm / "manifest.json"
        try:
            data = json.loads(man.read_text(encoding="utf-8")) if man.is_file() else {}
            data["default_battle"] = "default_battle.wav"
            man.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    else:
        bgm_path = bgm_files[0]

    # Point manifest aliases that are empty toward synthesized files
    man = cfg.assets_sfx / "manifest.json"
    try:
        data = json.loads(man.read_text(encoding="utf-8")) if man.is_file() else {"aliases": {}}
        for kind in REQUIRED_SFX:
            p = cfg.assets_sfx / f"{kind}.wav"
            if p.is_file():
                data.setdefault(kind, f"{kind}.wav")
        man.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    log(f"[audio] ready — synth={len(synth)} fetch={len(fetched)} bgm={bgm_path}")
    return {"fetched": fetched, "synthesized": synth, "bgm": str(bgm_path) if bgm_path else ""}


def default_bgm_path() -> Path | None:
    cfg = get_config()
    man = cfg.assets_bgm / "manifest.json"
    if man.is_file():
        name = (json.loads(man.read_text(encoding="utf-8")).get("default_battle") or "").strip()
        if name:
            p = cfg.assets_bgm / name
            if p.is_file():
                return p
    for p in list(cfg.assets_bgm.glob("*.wav")) + list(cfg.assets_bgm.glob("*.mp3")):
        return p
    return None
