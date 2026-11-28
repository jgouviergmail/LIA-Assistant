/**
 * What flies off a poked object: a puff of dust, leaves, sparkles, drops, a ladybird that
 * was minding its own business, or a pair of eyes that were watching all along. Each is a
 * pure function of the response's phase, drawn over the object for a second. No particle
 * system, no state.
 */
import type { Burst } from '../prop-antics';
import type { Point } from '../types';

const TAU = Math.PI * 2;
/** A stable pseudo-random share for the n-th piece of a burst. */
export function burstNoise(index: number, seed: number): number {
  const value = Math.sin(index * 127.1 + seed * 311.7) * 43758.5453;
  return value - Math.floor(value);
}
const fade = (phase: number, rise = 8, fall = 3) =>
  Math.max(0, Math.min(1, phase * rise, (1 - phase) * fall));

interface Shot {
  c: CanvasRenderingContext2D;
  /** The object's foot and top, in scene pixels. */
  foot: Point;
  top: Point;
  phase: number;
  seed: number;
}
function dot(c: CanvasRenderingContext2D, x: number, y: number, rx: number, ry = rx, turn = 0) {
  c.beginPath();
  c.ellipse(x, y, rx, ry, turn, 0, TAU);
  c.fill();
}
/** Four-pointed sparkle about its centre. */
export function sparkle(c: CanvasRenderingContext2D, x: number, y: number, size: number): void {
  c.beginPath();
  for (let point = 0; point < 8; point++) {
    const angle = (point / 8) * TAU,
      radius = point % 2 ? size * 0.28 : size;
    c.lineTo(x + Math.cos(angle) * radius, y + Math.sin(angle) * radius);
  }
  c.closePath();
  c.fill();
}

const BURSTS: Record<Burst, (shot: Shot) => void> = {
  dust: ({ c, foot, phase, seed }) => {
    c.fillStyle = '#e9dfc8';
    for (let puff = 0; puff < 5; puff++) {
      const side = puff - 2,
        grow = 2 + phase * (5 + burstNoise(puff, seed) * 3);
      c.globalAlpha = fade(phase, 10, 1.4) * 0.6;
      dot(
        c,
        foot.x + side * (5 + phase * 7),
        foot.y - phase * 5 - (puff % 2) * 2,
        grow,
        grow * 0.7
      );
    }
  },
  leaves: ({ c, foot, top, phase, seed }) => {
    for (let leaf = 0; leaf < 6; leaf++) {
      const start = burstNoise(leaf, seed) * 0.3,
        fall = Math.max(0, Math.min(1, (phase - start) / (1 - start)));
      const sway = Math.sin(fall * 9 + leaf) * 5;
      c.globalAlpha = fade(fall, 12, 4);
      c.fillStyle = leaf % 2 ? '#7fae54' : '#a9c466';
      dot(
        c,
        top.x + (burstNoise(leaf, seed + 3) - 0.5) * 22 + sway,
        top.y + (foot.y - top.y) * (0.15 + fall * 0.85),
        2.4,
        1.1,
        fall * 6 + leaf
      );
    }
  },
  feathers: ({ c, foot, top, phase, seed }) => {
    c.fillStyle = '#f6efe2';
    for (let feather = 0; feather < 4; feather++) {
      const fall = Math.max(0, Math.min(1, phase * 1.15 - feather * 0.06));
      c.globalAlpha = fade(fall, 12, 3);
      dot(
        c,
        top.x + (burstNoise(feather, seed) - 0.5) * 26 + Math.sin(fall * 7 + feather) * 7,
        top.y + (foot.y - top.y) * fall * 0.9,
        3,
        1,
        Math.sin(fall * 8 + feather) * 0.9
      );
    }
  },
  stars: ({ c, top, phase, seed }) => {
    c.fillStyle = '#fff4c2';
    for (let star = 0; star < 4; star++) {
      const angle = burstNoise(star, seed) * TAU,
        reach = 6 + phase * 12;
      const pop = Math.sin(Math.min(1, phase * 1.6 + star * 0.08) * Math.PI);
      c.globalAlpha = Math.max(0, pop);
      sparkle(
        c,
        top.x + Math.cos(angle) * reach,
        top.y + 4 + Math.sin(angle) * reach * 0.6,
        3.6 * pop
      );
    }
  },
  sparks: ({ c, top, phase, seed }) => {
    c.fillStyle = '#ffe28a';
    for (let spark = 0; spark < 6; spark++) {
      const angle = burstNoise(spark, seed) * TAU,
        reach = phase * (9 + burstNoise(spark, seed + 2) * 8);
      c.globalAlpha = fade(phase, 20, 2);
      dot(
        c,
        top.x + Math.cos(angle) * reach,
        top.y + 3 + Math.sin(angle) * reach * 0.7 + phase * 4,
        1
      );
    }
  },
  drops: ({ c, top, phase, seed }) => {
    c.fillStyle = '#d6f1ee';
    for (let drop = 0; drop < 7; drop++) {
      const side = (burstNoise(drop, seed) - 0.5) * 2,
        height = 9 + burstNoise(drop, seed + 4) * 9;
      c.globalAlpha = fade(phase, 14, 3) * 0.9;
      dot(
        c,
        top.x + side * 16 * phase,
        top.y + 2 - Math.sin(phase * Math.PI) * height + phase * phase * 9,
        1.3,
        1.7
      );
    }
  },
  spores: ({ c, top, phase, seed }) => {
    c.fillStyle = '#f4ecd2';
    for (let spore = 0; spore < 8; spore++) {
      c.globalAlpha = fade(phase, 8, 1.6) * 0.7;
      dot(
        c,
        top.x + (burstNoise(spore, seed) - 0.5) * 18 + Math.sin(phase * 5 + spore) * 3,
        top.y + 3 - phase * (8 + burstNoise(spore, seed + 1) * 12),
        0.9
      );
    }
  },
  // Lifted out of its hiding place, it walks off with what dignity it has left.
  bug: ({ c, foot, phase, seed }) => {
    const side = burstNoise(0, seed) < 0.5 ? -1 : 1,
      walk = Math.min(1, phase * 1.25);
    const x = foot.x + side * (6 + walk * 22),
      y = foot.y + 3 + walk * 5;
    c.globalAlpha = fade(phase, 10, 5);
    c.strokeStyle = '#2a2420';
    c.lineWidth = 0.6;
    for (const leg of [-1.6, 0, 1.6]) {
      const step = Math.sin(walk * 60 + leg) * 0.8;
      c.beginPath();
      c.moveTo(x + leg - 1, y - 0.6 + step);
      c.lineTo(x + leg + 1, y + 1.6 - step);
      c.stroke();
    }
    c.fillStyle = '#cf3a32';
    dot(c, x, y, 2.6, 2);
    c.fillStyle = '#2a2420';
    dot(c, x + side * 2.3, y + 0.3, 1.2);
    dot(c, x - side * 0.7, y - 0.5, 0.55);
    dot(c, x + side * 0.5, y + 0.6, 0.55);
  },
  // Two eyes open in the leaves, look both ways, blink and are gone.
  eyes: ({ c, foot, top, phase }) => {
    const at = { x: (foot.x + top.x) / 2, y: top.y + (foot.y - top.y) * 0.45 };
    const open = Math.max(0, Math.min(1, phase * 9, (0.9 - phase) * 9));
    const blink = Math.abs(phase - 0.55) < 0.035 ? 0.15 : 1;
    const look = Math.sin(phase * TAU * 1.5) * 1.1;
    c.globalAlpha = Math.min(1, open * 1.4);
    for (const side of [-1, 1]) {
      c.fillStyle = '#fbf8ee';
      dot(c, at.x + side * 3.4, at.y, 2.3, 2.6 * open * blink + 0.2);
      c.fillStyle = '#16211a';
      dot(c, at.x + side * 3.4 + look, at.y + 0.3, 1.05, 1.3 * open * blink + 0.1);
    }
  },
};

/** Paint one burst over an object; under reduced motion it holds its middle frame. */
export function paintBurst(
  c: CanvasRenderingContext2D,
  kind: Burst,
  foot: Point,
  top: Point,
  phase: number,
  seed: number,
  reduced: boolean
): void {
  c.save();
  BURSTS[kind]({ c, foot, top, phase: reduced ? 0.4 : phase, seed });
  c.restore();
}
