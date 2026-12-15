import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export const SwordSlash: React.FC<{ progress?: number }> = ({ progress }) => {
  const frame = useCurrentFrame();
  const p = progress ?? interpolate(frame, [0, 12], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">
        <defs>
          <linearGradient id="slash" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#9ef" stopOpacity={0} />
            <stop offset="50%" stopColor="#fff" stopOpacity={0.9} />
            <stop offset="100%" stopColor="#6cf" stopOpacity={0} />
          </linearGradient>
        </defs>
        <path
          d={`M ${10 + p * 10} ${70 - p * 40} Q 50 ${20 + p * 10} ${90 - p * 5} ${30 + p * 20}`}
          fill="none"
          stroke="url(#slash)"
          strokeWidth={2.5 + p}
          strokeDasharray="120"
          strokeDashoffset={120 * (1 - p)}
        />
        <path
          d={`M ${20} ${60} L ${40 + p * 30} ${25}`}
          fill="none"
          stroke="#ffe08a"
          strokeWidth="1"
          opacity={0.6 * p}
        />
      </svg>
    </AbsoluteFill>
  );
};
