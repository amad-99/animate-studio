import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

export const HillsideStation: React.FC = () => {
  const frame = useCurrentFrame();
  const dash = 400 - (frame % 120) * 3;
  return (
    <AbsoluteFill>
      <svg width="100%" height="100%" viewBox="0 0 1280 720">
        <defs>
          <linearGradient id="hs" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#8ec8f0" />
            <stop offset="100%" stopColor="#f0e0c0" />
          </linearGradient>
        </defs>
        <rect width="1280" height="720" fill="url(#hs)" />
        <path d="M0 420 Q400 360 800 420 T1280 400 L1280 720 L0 720Z" fill="#5a8a4a" />
        <rect x="480" y="360" width="280" height="120" fill="#d8c4a0" stroke="#4a3a28" strokeWidth="3" />
        <rect x="520" y="390" width="60" height="90" fill="#6a4a30" />
        <path d="M460 360 L620 300 L780 360" fill="#c45a4a" stroke="#4a3a28" strokeWidth="2" />
        <line x1="0" y1="500" x2="1280" y2="500" stroke="#444" strokeWidth="6" />
        <line
          x1="0"
          y1="510"
          x2="1280"
          y2="510"
          stroke="#ccc"
          strokeWidth="2"
          strokeDasharray="20 30"
          strokeDashoffset={dash}
        />
      </svg>
    </AbsoluteFill>
  );
};
