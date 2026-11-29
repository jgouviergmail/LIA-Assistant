/**
 * Kinetic typography: a line is split into words; each word rises out of a
 * blur on its own stagger (the landing's cosmos-rise, accelerated), may land
 * with a scale « slam » on a beat, and leaves the same way.
 */
import React, { type CSSProperties } from 'react';
import type { Segment } from '../copy';
import { clamp, easeIn, easeOut, ramp } from '../motion';

type Word = { text: string; gradient: boolean };

function words(segments: readonly Segment[] | string): Word[] {
  const list = typeof segments === 'string' ? [segments] : segments;
  const out: Word[] = [];
  for (const seg of list) {
    const gradient = typeof seg !== 'string';
    const text = typeof seg === 'string' ? seg : seg.g;
    for (const w of text.split(' ')) if (w) out.push({ text: w, gradient });
  }
  return out;
}

export type KineticProps = {
  frame: number;
  /** Frame the first word starts entering. */
  start: number;
  /** Frame the line has fully left, or undefined to stay. */
  end?: number;
  text: readonly Segment[] | string;
  x: number;
  y: number;
  size: number;
  align?: 'left' | 'center' | 'right';
  stagger?: number;
  /** Entrance duration of one word, in frames. */
  inDur?: number;
  slam?: boolean;
  weight?: number;
  color?: string;
  style?: CSSProperties;
};

export function Kinetic({
  frame,
  start,
  end,
  text,
  x,
  y,
  size,
  align = 'left',
  stagger = 4,
  inDur = 22,
  slam = false,
  weight = 800,
  color,
  style,
}: KineticProps) {
  const list = words(text);
  if (frame < start - 2) return null;
  if (end !== undefined && frame > end + 2) return null;
  const translate = align === 'center' ? '-50%' : align === 'right' ? '-100%' : '0';
  return (
    <div
      className="kt"
      style={{ left: x, top: y, fontSize: size, fontWeight: weight, color, transform: `translateX(${translate})`, ...style }}
    >
      {list.map((w, i) => {
        const p = ramp(frame, start + i * stagger, inDur, easeOut);
        const q = end === undefined ? 0 : ramp(frame, end - 14 + i * 2, 12, easeIn);
        const s = slam ? 1 + (1 - ramp(frame, start + i * stagger, 10, easeOut)) * 0.35 : 1;
        const opacity = clamp(p * 1.4) * (1 - q);
        const ty = (1 - p) * 0.42 - q * 0.22;
        const blur = (1 - p) * 14 + q * 10;
        return (
          <React.Fragment key={i}>
            <span
              className={w.gradient ? 'w g' : 'w'}
              style={{
                opacity,
                transform: `translateY(${ty}em) scale(${s})`,
                filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
              }}
            >
              {w.text}
            </span>
            {i < list.length - 1 ? ' ' : null}
          </React.Fragment>
        );
      })}
    </div>
  );
}

/** Two stacked lines that enter one after the other and leave together. */
export function KineticBlock({
  frame,
  start,
  end,
  lines,
  x,
  y,
  size,
  gap = 1.04,
  lineDelay = 12,
  align = 'left',
  slam,
}: {
  frame: number;
  start: number;
  end?: number;
  lines: readonly (readonly Segment[] | string)[];
  x: number;
  y: number;
  size: number;
  gap?: number;
  lineDelay?: number;
  align?: 'left' | 'center' | 'right';
  slam?: boolean;
}) {
  return (
    <>
      {lines.map((line, i) => (
        <Kinetic
          key={i}
          frame={frame}
          start={start + i * lineDelay}
          end={end}
          text={line}
          x={x}
          y={y + i * size * gap}
          size={size}
          align={align}
          slam={slam}
        />
      ))}
    </>
  );
}
