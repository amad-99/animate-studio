import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

/**
 * Slot for @remotion/lottie — syncs to Remotion frame clock.
 * Pass animationData JSON; if missing, renders nothing.
 */
export const LottieOverlay: React.FC<{
  animationData?: object | null;
  opacity?: number;
}> = ({ animationData, opacity = 1 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!animationData) return null;

  // Lazy require to keep typecheck soft if package shape differs
  let Lottie: React.ComponentType<{ animationData: object; currentFrame?: number }> | null = null;
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    Lottie = require("@remotion/lottie").Lottie;
  } catch {
    return null;
  }
  if (!Lottie) return null;

  return (
    <AbsoluteFill style={{ opacity, pointerEvents: "none" }}>
      <Lottie animationData={animationData} currentFrame={frame} />
      <span style={{ display: "none" }}>{fps}</span>
    </AbsoluteFill>
  );
};
