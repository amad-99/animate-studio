import React from "react";
import { AbsoluteFill } from "remotion";

/** Safe-zone guides for 9:16 vertical shorts (title-safe / action-safe). */
export const SafeZoneGuides: React.FC<{ aspect?: string; visible?: boolean }> = ({
  aspect = "9:16",
  visible = true,
}) => {
  if (!visible || aspect !== "9:16") return null;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div
        style={{
          position: "absolute",
          inset: "10% 6%",
          border: "1px dashed rgba(0,255,180,0.45)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: "14% 10%",
          border: "1px dashed rgba(255,220,80,0.4)",
        }}
      />
    </AbsoluteFill>
  );
};
