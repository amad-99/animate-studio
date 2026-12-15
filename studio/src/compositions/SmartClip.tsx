import React from "react";
import { AbsoluteFill, OffthreadVideo, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

/** AI clip edge trim, speed-ramp, and light-leak seam blend. */
export const SmartClip: React.FC<{
  src: string;
  trimStartSec?: number;
  speed?: number;
  lightLeak?: boolean;
}> = ({ src, trimStartSec = 0, speed = 1, lightLeak = true }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const fade = interpolate(frame, [0, 6, durationInFrames - 6, durationInFrames], [0, 1, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const resolved = src.startsWith("http") ? src : staticFile(src);
  return (
    <AbsoluteFill style={{ opacity: fade }}>
      <OffthreadVideo
        src={resolved}
        startFrom={Math.round(trimStartSec * fps)}
        playbackRate={speed}
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
      {lightLeak ? (
        <AbsoluteFill
          style={{
            background: `linear-gradient(90deg, transparent, rgba(255,200,120,${0.25 * (1 - fade)}), transparent)`,
            mixBlendMode: "screen",
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};
