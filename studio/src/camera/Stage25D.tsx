import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { CameraRig, type CameraMove } from "./CameraRig";

export const Stage25D: React.FC<{
  sky?: string;
  mid?: string;
  subject?: string;
  foreground?: string;
  move?: CameraMove;
}> = ({ sky, mid, subject, foreground, move = "dolly_zoom" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const parallax = (z: number) => `translateZ(${z}px) translateX(${Math.sin(t * 0.4) * (8 / Math.max(z, 1))}px)`;

  const layer = (src: string | undefined, z: number, scale = 1) =>
    src ? (
      <AbsoluteFill style={{ transform: `${parallax(z)} scale(${scale})`, transformStyle: "preserve-3d" }}>
        <Img src={src.startsWith("http") ? src : staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
      </AbsoluteFill>
    ) : null;

  return (
    <AbsoluteFill style={{ perspective: 800, background: "#102030" }}>
      <CameraRig move={move}>
        {layer(sky, 40, 1.05)}
        {layer(mid, 20, 1.02)}
        {layer(subject, 8, 1)}
        {layer(foreground, 2, 1.08)}
      </CameraRig>
    </AbsoluteFill>
  );
};
