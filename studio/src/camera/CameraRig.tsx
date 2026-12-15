import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { animeEase } from "../utils/animeEasing";

export type CameraMove =
  | "pan"
  | "truck"
  | "dolly_zoom"
  | "crane_up"
  | "whip_pan"
  | "dutch_tilt"
  | "handheld_breath";

export const CameraRig: React.FC<{
  move?: CameraMove;
  children: React.ReactNode;
  intensity?: number;
}> = ({ move = "pan", children, intensity = 1 }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const t = frame / Math.max(durationInFrames - 1, 1);
  const e = animeEase(move === "whip_pan" ? "shonenSnap" : "ghibliDrift", t);

  let transform = "";
  switch (move) {
    case "truck":
      transform = `translateX(${(e - 0.5) * 80 * intensity}px)`;
      break;
    case "dolly_zoom":
      transform = `scale(${1 + e * 0.12 * intensity}) translateY(${e * -10 * intensity}px)`;
      break;
    case "crane_up":
      transform = `translateY(${(1 - e) * 60 * intensity}px)`;
      break;
    case "whip_pan":
      transform = `translateX(${interpolate(frame, [0, fps * 0.35], [0, 200 * intensity], { extrapolateRight: "clamp" })}px)`;
      break;
    case "dutch_tilt":
      transform = `rotate(${(e - 0.5) * 8 * intensity}deg)`;
      break;
    case "handheld_breath":
      transform = `translate(${Math.sin(frame / fps) * 3 * intensity}px, ${Math.cos(frame / (fps * 1.3)) * 2 * intensity}px)`;
      break;
    default:
      transform = `translateX(${(e - 0.5) * 40 * intensity}px)`;
  }

  return <AbsoluteFill style={{ transform }}>{children}</AbsoluteFill>;
};
