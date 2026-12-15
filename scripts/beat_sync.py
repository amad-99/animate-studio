"""Onset detection for aligning cuts to music beats."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from scripts.renderer import log


def _load_mono(path: Path, target_sr: int = 22_050) -> tuple[np.ndarray, int]:
    try:
        import scipy.io.wavfile as wavfile  # type: ignore
        sr, data = wavfile.read(str(path))
        if data.ndim > 1:
            data = data.mean(axis=1)
        if np.issubdtype(data.dtype, np.integer):
            peak = float(np.iinfo(data.dtype).max)
            data = data.astype(np.float32) / max(peak, 1.0)
        else:
            data = data.astype(np.float32)
            peak = float(np.max(np.abs(data))) or 1.0
            if peak > 1.0:
                data = data / peak
        if sr != target_sr:
            from scipy import signal  # type: ignore
            n = int(len(data) * target_sr / sr)
            data = signal.resample(data, n).astype(np.float32)
            sr = target_sr
        return data, sr
    except ImportError:
        pass

    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
    if sw == 2:
        data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 1:
        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128) / 128.0
    else:
        data = np.frombuffer(frames, dtype=np.int32).astype(np.float32)
        data = data / np.max([np.max(np.abs(data)), 1.0])
    if nch > 1:
        data = data.reshape(-1, nch).mean(axis=1)
    if sr != target_sr and len(data) > 0:
        idx = np.linspace(0, len(data) - 1, int(len(data) * target_sr / sr))
        data = np.interp(idx, np.arange(len(data)), data).astype(np.float32)
        sr = target_sr
    return data, sr


def _onsets_scipy(y: np.ndarray, sr: int) -> list[float]:
    from scipy import signal  # type: ignore

    hop = 512
    frame = min(2048, len(y))
    if frame < 256:
        return [0.0]
    env = np.abs(signal.hilbert(y))
    env = env.reshape(-1, hop).mean(axis=1)
    env = env - np.mean(env)
    peaks, props = signal.find_peaks(env, height=np.std(env) * 0.5, distance=max(1, int(sr / hop / 4)))
    times = (peaks * hop) / float(sr)
    if len(times) == 0:
        return _onsets_energy(y, sr)
    return [float(t) for t in times]


def _onsets_energy(y: np.ndarray, sr: int) -> list[float]:
    hop = 512
    if len(y) < hop * 2:
        return [0.0]
    frames = np.array([
        np.sum(y[i : i + hop] ** 2)
        for i in range(0, len(y) - hop, hop)
    ])
    diff = np.maximum(0, np.diff(frames))
    thresh = np.mean(diff) + np.std(diff) * 0.75
    min_gap = max(1, int(0.12 * sr / hop))
    times: list[float] = []
    last = -min_gap
    for i, d in enumerate(diff):
        if d >= thresh and i - last >= min_gap:
            times.append((i * hop) / float(sr))
            last = i
    if not times:
        times = [0.0]
    return times


def detect_onsets(audio_path: str | Path) -> list[float]:
    """Return onset times in seconds for cut alignment."""
    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio not found: {path}")

    y, sr = _load_mono(path)
    try:
        from scipy import signal  # noqa: F401
        times = _onsets_scipy(y, sr)
    except ImportError:
        times = _onsets_energy(y, sr)

    log(f"[beat_sync] {len(times)} onsets in {path.name}")
    return times