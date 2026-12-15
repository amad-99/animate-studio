import { useMemo } from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";

export type MouthShape = "closed" | "half" | "open";

/**
 * Audio-driven lip-sync using volume envelope when audioData is provided.
 * Falls back to a deterministic idle chatter pattern.
 */
export function useLipSync(audioData?: { channelWaveforms?: Float32Array[] } | null): MouthShape {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return useMemo(() => {
    if (audioData?.channelWaveforms?.[0]) {
      const wave = audioData.channelWaveforms[0];
      const idx = Math.min(wave.length - 1, Math.floor((frame / fps) * (wave.length / Math.max(wave.length / fps, 1))));
      // sample a small window
      const start = Math.max(0, Math.floor((frame / Math.max(fps * 10, 1)) * wave.length));
      let sum = 0;
      const n = 64;
      for (let i = 0; i < n; i++) sum += Math.abs(wave[(start + i) % wave.length] || 0);
      const amp = sum / n;
      if (amp > 0.12) return "open";
      if (amp > 0.04) return "half";
      return "closed";
    }
    const cycle = frame % Math.round(fps * 0.45);
    if (cycle < 3) return "open";
    if (cycle < 6) return "half";
    return "closed";
  }, [audioData, frame, fps]);
}
