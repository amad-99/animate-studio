import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

export const RainyTokyoAlley: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill>
      <svg width="100%" height="100%" viewBox="0 0 1280 720">
        <rect width="1280" height="720" fill="#121820" />
        <rect x="0" y="0" width="280" height="720" fill="#1c2430" />
        <rect x="1000" y="0" width="280" height="720" fill="#1c2430" />
        <rect x="40" y="120" width="80" height="40" fill="#ff4fa3" opacity={0.7} />
        <rect x="1080" y="200" width="100" height="30" fill="#4fd0ff" opacity={0.7} />
        <rect y="560" width="1280" height="160" fill="#0a1018" />
        {Array.from({ length: 40 }, (_, i) => {
          const x = (i * 97 + frame * 5) % 1280;
          const y = (i * 53 + frame * 18) % 720;
          return <line key={i} x1={x} y1={y} x2={x - 4} y2={y + 18} stroke="#9ab" strokeWidth="1" opacity={0.5} />;
        })}
      </svg>
    </AbsoluteFill>
  );
};
