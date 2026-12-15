import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

export const ToriiGate: React.FC = () => {
  const frame = useCurrentFrame();
  const petal = (i: number) => {
    const x = ((i * 97 + frame * 2) % 1280);
    const y = ((i * 53 + frame * 3) % 400);
    return <circle key={i} cx={x} cy={y} r="4" fill="#f5b8c8" opacity={0.7} />;
  };
  return (
    <AbsoluteFill>
      <svg width="100%" height="100%" viewBox="0 0 1280 720">
        <rect width="1280" height="720" fill="#1a2838" />
        <rect y="480" width="1280" height="240" fill="#2a3a28" />
        <rect x="420" y="200" width="40" height="320" fill="#c23b2e" />
        <rect x="820" y="200" width="40" height="320" fill="#c23b2e" />
        <rect x="380" y="180" width="520" height="36" fill="#c23b2e" />
        <rect x="400" y="240" width="480" height="22" fill="#c23b2e" />
        {Array.from({ length: 18 }, (_, i) => petal(i))}
      </svg>
    </AbsoluteFill>
  );
};
