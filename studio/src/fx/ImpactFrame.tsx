import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

/** Opt-in vector ink-burst — never raw photo negative inversion. */
export const ImpactFrame: React.FC<{ intensity?: number }> = ({ intensity = 0.8 }) => {
  const frame = useCurrentFrame();
  const pulse = Math.max(0, 1 - (frame % 8) / 8) * intensity;
  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        background: `radial-gradient(circle at 50% 45%, rgba(255,250,240,${0.55 * pulse}) 0%, transparent 55%)`,
        mixBlendMode: "screen",
        boxShadow: `inset 0 0 ${40 * pulse}px rgba(20,10,0,${0.35 * pulse})`,
      }}
    >
      <svg width="100%" height="100%" style={{ opacity: 0.35 * pulse }}>
        <circle cx="50%" cy="45%" r={`${8 + pulse * 20}%`} fill="none" stroke="#1a1008" strokeWidth="3" />
        <circle cx="50%" cy="45%" r={`${12 + pulse * 28}%`} fill="none" stroke="#f5e6c8" strokeWidth="1.5" />
      </svg>
    </AbsoluteFill>
  );
};
