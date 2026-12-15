import { spring, interpolate, Easing } from "remotion";

export type EaseName =
  | "ghibliDrift"
  | "shonenSnap"
  | "anticipationPull"
  | "dramaticSettle"
  | "linear";

export function animeEase(name: EaseName, t: number): number {
  const x = Math.min(1, Math.max(0, t));
  switch (name) {
    case "ghibliDrift":
      return Easing.bezier(0.22, 0.61, 0.36, 1)(x);
    case "shonenSnap":
      return Easing.bezier(0.7, 0, 0.3, 1)(x);
    case "anticipationPull":
      return x < 0.35 ? Easing.in(Easing.quad)(x / 0.35) * -0.08 : Easing.out(Easing.cubic)((x - 0.35) / 0.65);
    case "dramaticSettle":
      return Easing.bezier(0.16, 1, 0.3, 1)(x);
    default:
      return x;
  }
}

export function springProgress(frame: number, fps: number, cfg?: { damping?: number; mass?: number; stiffness?: number }) {
  return spring({
    frame,
    fps,
    config: {
      damping: cfg?.damping ?? 18,
      mass: cfg?.mass ?? 0.9,
      stiffness: cfg?.stiffness ?? 80,
    },
  });
}

export function easeInterpolate(
  frame: number,
  input: [number, number],
  output: [number, number],
  ease: EaseName = "ghibliDrift",
) {
  const t = interpolate(frame, input, [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const e = animeEase(ease, t);
  return output[0] + (output[1] - output[0]) * e;
}
