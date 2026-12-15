import React from "react";
import { AbsoluteFill } from "remotion";

export const ShatteredArena: React.FC = () => (
  <AbsoluteFill>
    <svg width="100%" height="100%" viewBox="0 0 1280 720">
      <defs>
        <radialGradient id="sa" cx="50%" cy="40%" r="70%">
          <stop offset="0%" stopColor="#4a3050" />
          <stop offset="100%" stopColor="#120c18" />
        </radialGradient>
      </defs>
      <rect width="1280" height="720" fill="url(#sa)" />
      <polygon points="200,500 320,420 400,560" fill="#3a3530" />
      <polygon points="700,480 820,400 880,540 760,560" fill="#2e2a28" />
      <polygon points="500,520 560,460 620,540" fill="#45403a" />
      <line x1="100" y1="600" x2="1180" y2="580" stroke="#666" strokeWidth="2" />
      <circle cx="640" cy="300" r="40" fill="none" stroke="#7ef" strokeWidth="3" opacity={0.5} />
    </svg>
  </AbsoluteFill>
);
