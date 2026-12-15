/**
 * Deterministic GSAP bridge: always seek via timeline.seek(frame / fps).
 * Avoids wall-clock animation so Remotion frames stay reproducible.
 */
import { gsap } from "gsap";

export type GsapHandle = {
  seek: (frame: number, fps: number) => void;
  kill: () => void;
  timeline: gsap.core.Timeline;
};

export function createFrameTimeline(build: (tl: gsap.core.Timeline) => void): GsapHandle {
  const timeline = gsap.timeline({ paused: true });
  build(timeline);
  return {
    timeline,
    seek(frame: number, fps: number) {
      const t = frame / Math.max(fps, 1);
      timeline.seek(t, false);
    },
    kill() {
      timeline.kill();
    },
  };
}

export function seekGsap(tl: gsap.core.Timeline, frame: number, fps: number) {
  tl.seek(frame / Math.max(fps, 1), false);
}
