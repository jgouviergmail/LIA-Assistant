/**
 * The cosmos ground of the public site, animated: near-black field, the
 * three-blob nebula (blue top-left, violet right, cyan bottom), a seeded star
 * layer with parallax and twinkle, and a moving film grain.
 *
 * `warmth` (0..1) lets a scene turn the nebula toward a sunrise, `energy`
 * (0..1) lifts the glow on musical peaks, `drift` shifts the parallax.
 */
import React from 'react';
import { staticFile } from 'remotion';
import { rand } from '../motion';
import { HEIGHT, WIDTH } from '../timing';

const STARS = Array.from({ length: 240 }, (_, i) => ({
  x: rand(i * 3 + 1) * WIDTH * 1.2 - WIDTH * 0.1,
  y: rand(i * 3 + 2) * HEIGHT * 1.2 - HEIGHT * 0.1,
  r: 0.6 + rand(i * 3 + 3) ** 3 * 2.4,
  depth: 0.2 + rand(i * 7 + 5) * 0.8,
  phase: rand(i * 11 + 9) * Math.PI * 2,
}));

export function Cosmos({
  frame,
  energy = 0,
  warmth = 0,
  drift = 0,
  starOpacity = 1,
}: {
  frame: number;
  energy?: number;
  warmth?: number;
  drift?: number;
  starOpacity?: number;
}) {
  const t = frame / 60;
  const a = 0.3 + energy * 0.22;
  const blobs = [
    { x: 12 + Math.sin(t / 7) * 4, y: -6 + Math.cos(t / 9) * 3, w: 62, h: 46, c: `rgba(79,141,253,${a})` },
    { x: 88 + Math.cos(t / 8) * 4, y: 22 + Math.sin(t / 6) * 4, w: 54, h: 42, c: `rgba(139,92,246,${a * 0.95})` },
    { x: 30 + Math.sin(t / 10) * 5, y: 105 + Math.cos(t / 7) * 3, w: 50, h: 38, c: `rgba(56,212,245,${a * 0.7})` },
  ];
  const warm = `radial-gradient(70% 60% at 70% 40%, rgba(255,176,92,${0.22 * warmth}), transparent 70%)`;
  const background = [
    warm,
    ...blobs.map((b) => `radial-gradient(${b.w}% ${b.h}% at ${b.x}% ${b.y}%, ${b.c}, transparent 70%)`),
    '#06070f',
  ].join(',');
  const grainX = Math.floor(rand(frame) * 320);
  const grainY = Math.floor(rand(frame + 999) * 320);
  return (
    <>
      <div className="cosmos-layer" style={{ background }} />
      <svg
        width={WIDTH}
        height={HEIGHT}
        style={{ position: 'absolute', inset: 0, opacity: starOpacity }}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      >
        {STARS.map((s, i) => {
          const tw = 0.55 + 0.45 * Math.sin(t * (0.6 + s.depth) * 2 + s.phase);
          const x = (((s.x - drift * s.depth * 60 + t * 6 * s.depth) % (WIDTH * 1.2)) + WIDTH * 1.2) % (WIDTH * 1.2) - WIDTH * 0.1;
          return <circle key={i} cx={x} cy={s.y} r={s.r} fill="#dfe6ff" opacity={(0.25 + 0.6 * s.depth) * tw} />;
        })}
      </svg>
      <div
        className="grain"
        style={{
          backgroundImage: `url(${staticFile('promo/grain.png')})`,
          backgroundPosition: `${grainX}px ${grainY}px`,
          backgroundSize: '320px 320px',
        }}
      />
    </>
  );
}

export function Vignette({ strength = 1 }: { strength?: number }) {
  return <div className="vignette" style={{ opacity: strength }} />;
}

/** A giant outlined word behind a section, as on the landing's chapters. */
export function GhostWord({
  text,
  frame,
  x,
  y,
  size = 360,
  opacity = 1,
}: {
  text: string;
  frame: number;
  x: number;
  y: number;
  size?: number;
  opacity?: number;
}) {
  return (
    <div
      className="ghost-word"
      style={{ left: x - frame * 0.25, top: y, fontSize: size, opacity }}
    >
      {text}
    </div>
  );
}
