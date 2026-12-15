"""Optional Edge TTS synthesis with word-timing sidecar JSON."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from scripts.renderer import log


def _edge_tts():
    try:
        import edge_tts  # type: ignore
        return edge_tts
    except ImportError:
        return None


async def _synthesize_async(
    text: str,
    out_wav: Path,
    voice: str,
) -> dict[str, Any] | None:
    edge_tts = _edge_tts()
    if edge_tts is None:
        return None

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    timings_path = out_wav.with_suffix(".timings.json")
    communicate = edge_tts.Communicate(text, voice)
    words: list[dict[str, Any]] = []

    with open(out_wav, "wb") as audio_f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({
                    "text": chunk.get("text", ""),
                    "offsetMs": int(chunk.get("offset", 0) / 10_000),
                    "durationMs": int(chunk.get("duration", 0) / 10_000),
                })

    timings_path.write_text(json.dumps({"voice": voice, "words": words}, indent=2), encoding="utf-8")
    log(f"[edge_tts] wrote {out_wav} (+ timings)")
    return {"wav": str(out_wav.resolve()), "timings": str(timings_path.resolve()), "voice": voice}


def synthesize(
    text: str,
    out_wav: str | Path,
    voice: str = "en-US-AriaNeural",
) -> dict[str, Any] | None:
    """Synthesize speech to WAV; write ``.timings.json`` sibling. Returns None if edge-tts missing."""
    if not (text or "").strip():
        return None
    out = Path(out_wav)
    edge_tts = _edge_tts()
    if edge_tts is None:
        log("[edge_tts] package not installed — skip synthesis")
        return None

    try:
        return asyncio.run(_synthesize_async(text.strip(), out, voice))
    except Exception as e:
        log(f"[edge_tts] synthesis failed: {e}")
        return None