import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

export const CreditsRoll: React.FC<{ lines?: string[] }> = ({
  lines = ["Directed by Animate Studio", "Hybrid Remotion Engine", "Thank you for watching"],
}) => {
  const frame = useCurrentFrame();
  const { height } = useVideoConfig();
  const y = height - frame * 2;
  return (
    <AbsoluteFill style={{ background: "#05070c", color: "#e8e0d0", fontFamily: '"Cinzel", serif' }}>
      <div style={{ position: "absolute", top: y, width: "100%", textAlign: "center", lineHeight: 2.2, fontSize: 28 }}>
        {lines.map((l) => (
          <div key={l}>{l}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
};
