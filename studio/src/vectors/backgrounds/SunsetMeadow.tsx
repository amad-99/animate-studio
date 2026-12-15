import React from "react";
import { AbsoluteFill } from "remotion";

export const SunsetMeadow: React.FC = () => (
  <AbsoluteFill>
    <svg width="100%" height="100%" viewBox="0 0 1280 720">
      <defs>
        <linearGradient id="sm" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#2a3060" />
          <stop offset="45%" stopColor="#e07050" />
          <stop offset="100%" stopColor="#f5d080" />
        </linearGradient>
      </defs>
      <rect width="1280" height="720" fill="url(#sm)" />
      <circle cx="900" cy="280" r="70" fill="#ffe0a0" opacity={0.9} />
      <path d="M0 520 Q320 480 640 540 T1280 500 L1280 720 L0 720Z" fill="#4a7a3a" />
      <path d="M0 580 Q400 560 800 600 T1280 570 L1280 720 L0 720Z" fill="#3a6a30" />
    </svg>
  </AbsoluteFill>
);
