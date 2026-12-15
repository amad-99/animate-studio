import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

export const GhibliSky: React.FC<{
  width: number;
  height: number;
  timeOfDay?: "day" | "golden-hour" | "night" | "twilight";
}> = ({ timeOfDay = "golden-hour" }) => {
  const frame = useCurrentFrame();
  const drift = (frame % 480) / 480;
  const pal =
    timeOfDay === "night"
      ? ["#0b1a33", "#1a3355", "#2a4060"]
      : timeOfDay === "twilight"
        ? ["#1a2040", "#6a3a70", "#e8a070"]
        : timeOfDay === "day"
          ? ["#7ec8f0", "#b8dff5", "#eef6ff"]
          : ["#3a5080", "#e09060", "#f5d9a8"];

  return (
    <AbsoluteFill>
      <svg width="100%" height="100%" viewBox="0 0 1280 720" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={pal[0]} />
            <stop offset="55%" stopColor={pal[1]} />
            <stop offset="100%" stopColor={pal[2]} />
          </linearGradient>
        </defs>
        <rect width="1280" height="720" fill="url(#sky)" />
        <ellipse cx={200 + drift * 400} cy={140} rx={120} ry={40} fill="rgba(255,255,255,0.35)" />
        <ellipse cx={520 + drift * 200} cy={180} rx={90} ry={32} fill="rgba(255,255,255,0.28)" />
        <ellipse cx={900 - drift * 150} cy={120} rx={140} ry={36} fill="rgba(255,252,245,0.3)" />
        <path d="M0 520 Q 320 480 640 530 T 1280 510 L 1280 720 L 0 720 Z" fill="#3d6b4f" opacity={0.85} />
        <path d="M0 560 Q 400 540 700 580 T 1280 560 L 1280 720 L 0 720 Z" fill="#2f5a40" />
      </svg>
    </AbsoluteFill>
  );
};
