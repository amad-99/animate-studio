import { useCurrentFrame, useVideoConfig } from "remotion";

/**
 * Hold character motion "on 2s" (12fps) or "on 3s" (~8fps) while camera stays at composition fps.
 */
export function useAnimeFrame(step: 2 | 3 = 2): {
  frame: number;
  held: number;
  t: number;
  heldT: number;
  fps: number;
} {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const held = Math.floor(frame / step) * step;
  return {
    frame,
    held,
    t: frame / fps,
    heldT: held / fps,
    fps,
  };
}
