import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame, interpolate } from "remotion";

export const BeforeAfter: React.FC<{ before?: string; after?: string }> = ({ before, after }) => {
  const frame = useCurrentFrame();
  const split = interpolate(frame, [0, 60], [15, 85], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {before ? (
        <Img src={staticFile(before)} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" }} />
      ) : (
        <AbsoluteFill style={{ background: "#333" }} />
      )}
      <AbsoluteFill style={{ clipPath: `inset(0 0 0 ${split}%)` }}>
        {after ? (
          <Img src={staticFile(after)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
        ) : (
          <AbsoluteFill style={{ background: "linear-gradient(160deg,#3d5a4a,#c4a574)" }} />
        )}
      </AbsoluteFill>
      <div
        style={{
          position: "absolute",
          left: `${split}%`,
          top: 0,
          bottom: 0,
          width: 3,
          background: "#fff",
          boxShadow: "0 0 8px #000",
        }}
      />
    </AbsoluteFill>
  );
};
