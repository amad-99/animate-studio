import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";

export const AnimeCutIn: React.FC<{ src?: string; label?: string }> = ({ src, label = "CLOSE-UP" }) => {
  const frame = useCurrentFrame();
  const slide = interpolate(frame, [0, 8], [40, 0], { extrapolateRight: "clamp" });
  const opacity = interpolate(frame, [0, 4], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill
      style={{
        clipPath: "polygon(8% 15%, 92% 8%, 95% 85%, 5% 92%)",
        transform: `translate(${slide}px, ${-slide * 0.3}px) rotate(-6deg)`,
        opacity,
        border: "3px solid #fff",
        boxShadow: "0 8px 24px rgba(0,0,0,0.5)",
        overflow: "hidden",
      }}
    >
      {src ? (
        <Img src={src.startsWith("http") ? src : staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
      ) : (
        <AbsoluteFill style={{ background: "radial-gradient(circle, #844, #211)" }} />
      )}
      <div
        style={{
          position: "absolute",
          bottom: 12,
          right: 16,
          color: "#fff",
          fontFamily: "Dela Gothic One, sans-serif",
          fontSize: 18,
          textShadow: "0 2px 0 #000",
        }}
      >
        {label}
      </div>
    </AbsoluteFill>
  );
};
