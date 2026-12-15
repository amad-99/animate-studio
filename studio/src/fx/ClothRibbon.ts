/** Simple Verlet cloth / scarf / ribbon simulator for cutout characters. */

export type Vec2 = { x: number; y: number };

export type RibbonState = {
  points: Vec2[];
  prev: Vec2[];
};

export function createRibbon(anchor: Vec2, segments = 8, spacing = 12): RibbonState {
  const points: Vec2[] = [];
  const prev: Vec2[] = [];
  for (let i = 0; i < segments; i++) {
    const p = { x: anchor.x, y: anchor.y + i * spacing };
    points.push(p);
    prev.push({ ...p });
  }
  return { points, prev };
}

export function stepRibbon(
  state: RibbonState,
  anchor: Vec2,
  wind: Vec2 = { x: 0.15, y: 0.05 },
  iterations = 2,
): RibbonState {
  const { points, prev } = state;
  const spacing = Math.hypot(points[1].x - points[0].x, points[1].y - points[0].y) || 12;
  points[0] = { ...anchor };
  for (let i = 1; i < points.length; i++) {
    const x = points[i].x;
    const y = points[i].y;
    const vx = x - prev[i].x + wind.x;
    const vy = y - prev[i].y + wind.y + 0.35;
    prev[i] = { x, y };
    points[i] = { x: x + vx * 0.92, y: y + vy * 0.92 };
  }
  for (let k = 0; k < iterations; k++) {
    for (let i = 1; i < points.length; i++) {
      const dx = points[i].x - points[i - 1].x;
      const dy = points[i].y - points[i - 1].y;
      const dist = Math.hypot(dx, dy) || 1;
      const diff = (dist - spacing) / dist;
      const ox = dx * 0.5 * diff;
      const oy = dy * 0.5 * diff;
      if (i - 1 !== 0) {
        points[i - 1].x += ox;
        points[i - 1].y += oy;
      }
      points[i].x -= ox;
      points[i].y -= oy;
    }
  }
  return { points, prev };
}
