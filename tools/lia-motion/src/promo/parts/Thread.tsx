/**
 * « Le fil » — the luminous thread that runs through the film.
 *
 * A centripetal Catmull-Rom spline is sampled once into a polyline with
 * cumulative arc length, so any portion [t0, t1] of it can be drawn and any
 * point located by arc-length fraction, frame by frame, without the DOM.
 */
import React from 'react';

export type Point = { x: number; y: number };

export type Spline = {
  points: Point[];
  lengths: number[];
  total: number;
};

/** Sample a centripetal Catmull-Rom spline through `pts` (at least 2 points). */
export function makeSpline(pts: Point[], samplesPerSegment = 48): Spline {
  const p = [pts[0], ...pts, pts[pts.length - 1]];
  const out: Point[] = [];
  const alpha = 0.5;
  // Knots must strictly increase: a duplicated end point would otherwise give
  // a zero-length knot interval whose blend weights no longer sum to one.
  const tj = (ti: number, a: Point, b: Point) => ti + Math.max(Math.hypot(b.x - a.x, b.y - a.y) ** alpha, 1e-3);
  for (let i = 0; i < p.length - 3; i++) {
    const [p0, p1, p2, p3] = [p[i], p[i + 1], p[i + 2], p[i + 3]];
    const t0 = 0;
    const t1 = tj(t0, p0, p1);
    const t2 = tj(t1, p1, p2);
    const t3 = tj(t2, p2, p3);
    for (let s = 0; s < samplesPerSegment; s++) {
      const t = t1 + ((t2 - t1) * s) / samplesPerSegment;
      const mix = (a: Point, b: Point, ta: number, tb: number): Point => {
        const d = tb - ta;
        return { x: ((tb - t) / d) * a.x + ((t - ta) / d) * b.x, y: ((tb - t) / d) * a.y + ((t - ta) / d) * b.y };
      };
      const a1 = mix(p0, p1, t0, t1);
      const a2 = mix(p1, p2, t1, t2);
      const a3 = mix(p2, p3, t2, t3);
      const b1 = mix(a1, a2, t0, t2);
      const b2 = mix(a2, a3, t1, t3);
      out.push(mix(b1, b2, t1, t2));
    }
  }
  out.push(pts[pts.length - 1]);
  const lengths = [0];
  for (let i = 1; i < out.length; i++) lengths.push(lengths[i - 1] + Math.hypot(out[i].x - out[i - 1].x, out[i].y - out[i - 1].y));
  return { points: out, lengths, total: lengths[lengths.length - 1] };
}

function indexAt(s: Spline, t: number): { i: number; f: number } {
  const target = Math.max(0, Math.min(1, t)) * s.total;
  let lo = 0;
  let hi = s.lengths.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (s.lengths[mid] < target) lo = mid;
    else hi = mid;
  }
  const seg = s.lengths[hi] - s.lengths[lo] || 1;
  return { i: lo, f: (target - s.lengths[lo]) / seg };
}

export function pointAt(s: Spline, t: number): Point {
  const { i, f } = indexAt(s, t);
  const a = s.points[i];
  const b = s.points[Math.min(i + 1, s.points.length - 1)];
  return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
}

/** SVG path data of the portion of the spline between t0 and t1. */
export function slicePath(s: Spline, t0: number, t1: number): string {
  if (t1 <= t0) return '';
  const a = indexAt(s, t0);
  const b = indexAt(s, t1);
  const start = pointAt(s, t0);
  const end = pointAt(s, t1);
  let d = `M${start.x.toFixed(1)},${start.y.toFixed(1)}`;
  for (let i = a.i + 1; i <= b.i; i++) d += `L${s.points[i].x.toFixed(1)},${s.points[i].y.toFixed(1)}`;
  return `${d}L${end.x.toFixed(1)},${end.y.toFixed(1)}`;
}

/**
 * Draw the thread from `tail` to `head` (arc-length fractions), with a bright
 * comet head. `width` scales the stroke, `opacity` the whole thread.
 */
export function Thread({
  id,
  spline,
  head,
  tail = 0,
  width = 1,
  opacity = 1,
  showHead = true,
  width2 = 1920,
}: {
  id: string;
  spline: Spline;
  head: number;
  tail?: number;
  width?: number;
  opacity?: number;
  showHead?: boolean;
  width2?: number;
}) {
  if (opacity <= 0 || head <= tail) return null;
  const d = slicePath(spline, tail, head);
  const tip = pointAt(spline, head);
  return (
    <svg
      width={width2}
      height={1080}
      viewBox={`0 0 ${width2} 1080`}
      style={{ position: 'absolute', left: 0, top: 0, overflow: 'visible', opacity, pointerEvents: 'none' }}
    >
      <defs>
        <linearGradient id={`${id}-g`} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2={width2} y2="0">
          <stop offset="0" stopColor="#4f8dfd" />
          <stop offset="0.55" stopColor="#8b5cf6" />
          <stop offset="1" stopColor="#38d4f5" />
        </linearGradient>
        <filter id={`${id}-b`} x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation={9 * width} />
        </filter>
        <radialGradient id={`${id}-h`}>
          <stop offset="0" stopColor="#ffffff" stopOpacity="1" />
          <stop offset="0.25" stopColor="#bcd3ff" stopOpacity="0.85" />
          <stop offset="1" stopColor="#8b5cf6" stopOpacity="0" />
        </radialGradient>
      </defs>
      <path d={d} fill="none" stroke={`url(#${id}-g)`} strokeWidth={16 * width} strokeLinecap="round" strokeLinejoin="round" opacity={0.6} filter={`url(#${id}-b)`} />
      <path d={d} fill="none" stroke={`url(#${id}-g)`} strokeWidth={4.5 * width} strokeLinecap="round" strokeLinejoin="round" />
      <path d={d} fill="none" stroke="#ffffff" strokeWidth={1.6 * width} strokeLinecap="round" strokeLinejoin="round" opacity={0.85} />
      {showHead && (
        <>
          <circle cx={tip.x} cy={tip.y} r={34 * width} fill={`url(#${id}-h)`} />
          <circle cx={tip.x} cy={tip.y} r={6 * width} fill="#ffffff" />
        </>
      )}
    </svg>
  );
}
