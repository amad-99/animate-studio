import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

export const AnimeSmoke: React.FC<{ x?: number; y?: number; seed?: number }> = ({
  x = 0.5,
  y = 0.7,
  seed = 1,
}) => {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const t = frame / 24;
  const blobs = Array.from({ length: 5 }, (_, i) => {
    const s = seed * 17 + i * 31;
    const ox = Math.sin(t * 0.8 + s) * 30;
    const oy = -t * (20 + i * 8) + Math.cos(t + s) * 10;
    const r = 28 + i * 12 + Math.sin(t + i) * 6;
    return { ox, oy, r, op: 0.18 - i * 0.02 };
  });
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width={width} height={height}>
        {blobs.map((b, i) => (
          <ellipse
            key={i}
            cx={x * width + b.ox}
            cy={y * height + b.oy}
            rx={b.r}
            ry={b.r * 0.7}
            fill={`rgba(220,220,230,${Math.max(0, b.op)})`}
          />
        ))}
      </svg>
    </AbsoluteFill>
  );
};
