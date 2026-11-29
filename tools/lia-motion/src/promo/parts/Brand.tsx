/**
 * Brand pieces drawn from the product's own files, never redrawn freehand:
 * the canonical mark is `apps/web/public/v4-lia-brain.svg` (owner decision
 * 2026-08-22), reproduced here node for node so its network can assemble on
 * screen; domain tiles reuse the briefing's domain colour code
 * (`apps/web/src/lib/domain-tone.ts`) with filled Material Symbols, as display
 * cards do.
 */
import React, { type CSSProperties } from 'react';
import { clamp, easeOut } from '../motion';

/** v4-lia-brain.svg, 32-unit geometry. `build` 0..1 assembles it. */
export function LiaMark({ size, build = 1, glow = 0, style }: { size: number; build?: number; glow?: number; style?: CSSProperties }) {
  const b = clamp(build);
  const rect = clamp(b / 0.35);
  const line = (k: number) => clamp((b - 0.3 - k * 0.06) / 0.3);
  const node = (k: number) => {
    const t = clamp((b - 0.22 - k * 0.07) / 0.25);
    return t >= 1 ? 1 : t + Math.sin(t * Math.PI) * 0.45;
  };
  const lines: Array<[number, number, number, number, string]> = [
    [12, 12, 20, 12, 'white'],
    [12, 12, 16, 18, 'white'],
    [20, 12, 16, 18, 'white'],
    [16, 18, 10, 20, '#93c5fd'],
    [16, 18, 22, 20, '#93c5fd'],
  ];
  const nodes: Array<[number, number, number, string]> = [
    [12, 12, 2.5, 'white'],
    [20, 12, 2.5, 'white'],
    [16, 18, 2.5, 'white'],
    [10, 20, 2, '#93c5fd'],
    [22, 20, 2, '#93c5fd'],
  ];
  return (
    <div style={{ position: 'absolute', width: size, height: size, ...style }}>
      {glow > 0 && (
        <div
          style={{
            position: 'absolute',
            inset: -size * 0.6,
            borderRadius: '50%',
            background: 'radial-gradient(closest-side, rgba(124,58,237,0.55), rgba(37,99,235,0.25) 55%, transparent)',
            opacity: glow,
            filter: 'blur(8px)',
          }}
        />
      )}
      <svg width={size} height={size} viewBox="0 0 32 32" style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
        <defs>
          <linearGradient id="lia-mark-grad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#2563eb" />
            <stop offset="100%" stopColor="#7c3aed" />
          </linearGradient>
          <linearGradient id="lia-mark-sheen" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.28" />
            <stop offset="55%" stopColor="#ffffff" stopOpacity="0" />
          </linearGradient>
        </defs>
        <g style={{ transformOrigin: '16px 16px', transform: `scale(${0.6 + 0.4 * easeOut(rect)})` }} opacity={rect}>
          <rect width="32" height="32" rx="8" fill="url(#lia-mark-grad)" />
          <rect width="32" height="32" rx="8" fill="url(#lia-mark-sheen)" />
        </g>
        {lines.map(([x1, y1, x2, y2, c], k) => {
          const t = line(k);
          return t > 0 ? (
            <line key={k} x1={x1} y1={y1} x2={x1 + (x2 - x1) * t} y2={y1 + (y2 - y1) * t} stroke={c} strokeWidth="1.5" strokeLinecap="round" />
          ) : null;
        })}
        {nodes.map(([cx, cy, r, c], k) => {
          const s = node(k);
          return s > 0 ? <circle key={k} cx={cx} cy={cy} r={r * s} fill={c} /> : null;
        })}
      </svg>
    </div>
  );
}

export const TONES = {
  emerald: ['#34d399', '#059669'],
  violet: ['#a78bfa', '#7c3aed'],
  rose: ['#fb7185', '#e11d48'],
  amber: ['#fbbf24', '#d97706'],
  teal: ['#2dd4bf', '#0d9488'],
  orange: ['#fb923c', '#ea580c'],
  sky: ['#38bdf8', '#0284c7'],
  indigo: ['#818cf8', '#4f46e5'],
  fuchsia: ['#e879f9', '#c026d3'],
  red: ['#f87171', '#dc2626'],
  blue: ['#60a5fa', '#2563eb'],
  cyan: ['#67e8f9', '#0891b2'],
} as const;
export type Tone = keyof typeof TONES;

/** A domain tile: two-stop tint at 135°, filled Material Symbol in white. */
export function DomainTile({
  icon,
  tone,
  size,
  style,
  glow = 0.45,
}: {
  icon: string;
  tone: Tone;
  size: number;
  style?: CSSProperties;
  glow?: number;
}) {
  const [a, b] = TONES[tone];
  return (
    <div
      className="tile"
      style={{
        width: size,
        height: size,
        borderRadius: size * 0.27,
        background: `linear-gradient(135deg, ${a}, ${b})`,
        boxShadow: `0 ${size * 0.12}px ${size * 0.3}px rgba(0,0,0,0.45), 0 0 ${size * 0.5}px ${hexA(b, glow)}`,
        ...style,
      }}
    >
      <span className="sym" style={{ fontSize: size * 0.54 }}>
        {icon}
      </span>
    </div>
  );
}

/** A tinted icon tile as the app draws it inside cards (tone at low alpha). */
export function IconChip({ icon, tone, size = 52 }: { icon: string; tone: Tone; size?: number }) {
  const [, b] = TONES[tone];
  return (
    <div className="ic-tile" style={{ width: size, height: size, background: hexA(b, 0.12), color: b }}>
      <span className="sym" style={{ fontSize: size * 0.56 }}>
        {icon}
      </span>
    </div>
  );
}

export function hexA(hex: string, alpha: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}
