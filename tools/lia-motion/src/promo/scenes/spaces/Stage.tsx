/**
 * The stage every space of « Tes espaces à toi » plays on: its window flies in on the right as
 * the inbox's does, the space's name, a two-line title and a picture of the moment it serves
 * stand on the left, a pointer acts, and the window leaves for the next space. Shared pieces of
 * the product's pages (a page head, the steps of a session, a chip, a toast) are drawn here
 * once, after the product's own screens.
 */
import React, { type CSSProperties, type ReactNode } from 'react';
import { Img, staticFile } from 'remotion';
import type { LucideIcon } from 'lucide-react';
import { Check } from 'lucide-react';
import { clamp, easeIn, easeInOut, easeOut, lerp, pop, ramp, SNAPPY, SOFT } from '../../motion';
import { AppWindow, Cursor } from '../../parts/Ui';
import { KineticBlock } from '../../parts/Type';
import type { Segment } from '../../copy';

/** The window of a space, as large as the inbox's. */
export const W = 1120;
export const H = 860;
/** The window's content starts under its 84-px bar. */
const BAR = 84;

export type Pose = { cx: number; cy: number; s: number; ry: number; rx: number; o: number };
const P_IN: Pose = { cx: 1620, cy: 600, s: 0.9, ry: -30, rx: 6, o: 0 };
export const P_MAIN: Pose = { cx: 1300, cy: 540, s: 1, ry: -5, rx: 1.5, o: 1 };
const P_OUT: Pose = { cx: 960, cy: 560, s: 0.88, ry: 22, rx: 4, o: 0 };

const mix = (a: Pose, b: Pose, t: number): Pose => ({
  cx: lerp(a.cx, b.cx, t),
  cy: lerp(a.cy, b.cy, t),
  s: lerp(a.s, b.s, t),
  ry: lerp(a.ry, b.ry, t),
  rx: lerp(a.rx, b.rx, t),
  o: lerp(a.o, b.o, t),
});

/** Where the window stands at frame `s` of a space lasting `length` frames. */
export function poseAt(s: number, length: number): Pose {
  // In over the previous window's last frames, out before the next one is half in: the two
  // cross while both are faint.
  const shown = mix(P_IN, P_MAIN, ramp(s, -10, 36, easeOut));
  return mix(shown, P_OUT, ramp(s, length - 30, 24, easeIn));
}

/** A point of the window's content (below its bar) on the screen, at the main pose. */
export const toScreen = (x: number, y: number, p: Pose = P_MAIN) => ({
  x: p.cx + p.s * (x - W / 2),
  y: p.cy + p.s * (y + BAR - H / 2),
});

type Point = { x: number; y: number };

/** The pointer's path through the gestures: a gentle arc from one target to the next. */
export function pointerAt(s: number, from: Point, stops: Array<{ at: number; to: Point }>): Point {
  let here = from;
  let previous = from;
  for (const stop of stops) {
    const travel = ramp(s, stop.at - 46, 42, easeInOut);
    if (travel <= 0) break;
    here = {
      x: lerp(previous.x, stop.to.x, travel),
      y: lerp(previous.y, stop.to.y, travel) + Math.sin(travel * Math.PI) * 16,
    };
    previous = stop.to;
  }
  return here;
}

/** The space's own name, as its page names it, above the title. */
function SpaceLabel({ s, icon: Icon, name }: { s: number; icon: LucideIcon; name: string }) {
  const show = pop(s, 6, SNAPPY);
  return (
    <div
      style={{
        position: 'absolute',
        left: 96,
        top: 236,
        display: 'flex',
        alignItems: 'center',
        gap: 16,
        opacity: clamp(show * 1.4),
        transform: `translateX(${(1 - show) * -40}px)`,
      }}
    >
      <span
        style={{
          width: 58,
          height: 58,
          borderRadius: 16,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'linear-gradient(140deg, #6366f1, #0ea5e9)',
          boxShadow: '0 10px 30px rgba(14,165,233,0.35)',
        }}
      >
        <Icon size={32} color="#fff" strokeWidth={2.2} />
      </span>
      <span style={{ fontSize: 30, fontWeight: 750, letterSpacing: '0.16em', color: '#a5d8ff' }}>{name.toUpperCase()}</span>
    </div>
  );
}

/**
 * The picture that illustrates a space (`public/promo/spaces`, generated for the film: its
 * `manifest.json` holds the model, the prompts and the hashes), and the point its slow push-in
 * closes on.
 */
export type Picture = { file: string; focus: string };

/** The picture under the title: it arrives after the title's first line and leaves with the name. */
function Illustration({ s, length, picture }: { s: number; length: number; picture: Picture }) {
  const show = pop(s, 34, SOFT);
  const leave = ramp(s, length - 40, 22, easeIn);
  return (
    <div
      style={{
        position: 'absolute',
        left: 96,
        top: 612,
        width: 560,
        height: 373,
        borderRadius: 22,
        overflow: 'hidden',
        boxShadow: '0 26px 60px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,255,255,0.14)',
        opacity: clamp(show * 1.3) * (1 - leave),
        transform: `translateY(${(1 - show) * 40 + leave * 12}px) scale(${0.94 + 0.06 * show})`,
        transformOrigin: 'left top',
      }}
    >
      <Img
        src={staticFile(`promo/spaces/${picture.file}`)}
        style={{
          width: '100%',
          height: '100%',
          objectFit: 'cover',
          transformOrigin: picture.focus,
          transform: `scale(${1.04 + 0.08 * ramp(s, 0, length, easeOut)})`,
        }}
      />
    </div>
  );
}

/** One space: its window, its name, title and picture, and the person's pointer. */
export function Stage({
  s,
  length,
  icon,
  name,
  title,
  picture,
  clicks,
  pointer,
  children,
}: {
  /** Frame from the space's origin. */
  s: number;
  /** How long the space lasts, in frames. */
  length: number;
  icon: LucideIcon;
  name: string;
  title: readonly (readonly Segment[] | string)[];
  picture: Picture;
  /** The frames the pointer presses at. */
  clicks: number[];
  /** Where the pointer stands, or null while it is away. */
  pointer: Point | null;
  children: ReactNode;
}) {
  const pose = poseAt(s, length);
  const pressed = clicks.some((c) => s >= c && s < c + 8);
  const last = Math.max(...clicks.filter((c) => s >= c));
  const ripple = Number.isFinite(last) ? clamp((s - last) / 22) : 0;
  const leaving = 1 - ramp(s, length - 40, 22, easeIn);
  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <div style={{ position: 'absolute', inset: 0, perspective: 2400 }}>
        <div
          style={{
            position: 'absolute',
            left: pose.cx - W / 2,
            top: pose.cy - H / 2,
            width: W,
            height: H,
            opacity: pose.o,
            transform: `scale(${pose.s}) rotateY(${pose.ry}deg) rotateX(${pose.rx}deg)`,
          }}
        >
          {children}
        </div>
      </div>
      <div style={{ opacity: leaving }}>
        <SpaceLabel s={s} icon={icon} name={name} />
      </div>
      <Illustration s={s} length={length} picture={picture} />
      <KineticBlock frame={s} start={14} end={length - 30} lines={title} x={96} y={350} size={92} slam />
      {pointer && (
        <div style={{ opacity: leaving }}>
          <Cursor x={pointer.x} y={pointer.y} press={pressed ? 1 : 0} ripple={ripple} />
        </div>
      )}
    </div>
  );
}

/** A space's window, its header naming where the person is. */
export function SpaceWindow({ active, children }: { active: string; children: ReactNode }) {
  return (
    <AppWindow width={W} height={H} active={active}>
      {children}
    </AppWindow>
  );
}

/** The head of a page: its icon and title, and the line under it. */
export function PageHead({ icon: Icon, title, intro, aside }: { icon: LucideIcon; title: string; intro?: string; aside?: ReactNode }) {
  return (
    <div style={{ position: 'absolute', left: 28, right: 28, top: 18 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
        <Icon size={34} color="#00619b" strokeWidth={2.2} />
        <span style={{ fontSize: 34, fontWeight: 750, color: '#1d2430', letterSpacing: '-0.01em' }}>{title}</span>
        <span style={{ flex: 1 }} />
        {aside}
      </div>
      {intro && <div style={{ marginTop: 8, fontSize: 17, color: '#5b6472' }}>{intro}</div>}
    </div>
  );
}

/** The steps of a session, the current one numbered in the theme colour. */
export function Steps({ steps, current, top, s, advanceAt }: { steps: string[]; current: number; top: number; s?: number; advanceAt?: number }) {
  const step = advanceAt !== undefined && s !== undefined && s >= advanceAt ? current + 1 : current;
  return (
    <div
      className="card"
      style={{ position: 'absolute', left: 16, right: 16, top, height: 54, borderRadius: 14, display: 'flex', alignItems: 'center', padding: '0 18px', background: '#faf9f6' }}
    >
      {steps.map((label, i) => {
        const done = i < step;
        const now = i === step;
        return (
          <div key={label} style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                width: 28,
                height: 28,
                borderRadius: 999,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: 15,
                fontWeight: 700,
                color: now ? '#fff' : '#5b6472',
                background: now ? '#00619b' : 'rgba(31,41,55,0.08)',
              }}
            >
              {done ? <Check size={16} strokeWidth={2.8} /> : i + 1}
            </span>
            <span style={{ fontSize: 18, fontWeight: now ? 700 : 500, color: now ? '#00619b' : '#4b5563' }}>{label}</span>
          </div>
        );
      })}
    </div>
  );
}

/** A small label-and-value chip, as the product's settings chips. */
export function Chip({ label, value, style }: { label?: string; value: string; style?: CSSProperties }) {
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        padding: '6px 12px',
        borderRadius: 10,
        border: '1px solid #e1ddd5',
        background: 'rgba(255,255,255,0.6)',
        fontSize: 15,
        color: '#4b5563',
        whiteSpace: 'nowrap',
        ...style,
      }}
    >
      {label && <span>{label}</span>}
      <b style={{ color: '#1d2430', fontWeight: 650 }}>{value}</b>
    </span>
  );
}

/** The dark toast the product shows when an act is done. */
export function Toast({ s, at, hold = 110, children }: { s: number; at: number; hold?: number; children: ReactNode }) {
  if (s < at) return null;
  const show = pop(s, at, SOFT) * (1 - ramp(s, at + hold, 18, easeIn));
  return (
    <div
      style={{
        position: 'absolute',
        left: W / 2 - 300,
        bottom: 24,
        width: 600,
        padding: '14px 20px',
        borderRadius: 14,
        background: '#1f2937',
        color: '#f3f4f6',
        fontSize: 18,
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        boxShadow: '0 18px 40px rgba(0,0,0,0.3)',
        opacity: clamp(show * 1.3),
        transform: `translateY(${(1 - show) * 30}px)`,
        zIndex: 40,
      }}
    >
      <Check size={20} color="#34d399" strokeWidth={2.6} />
      {children}
    </div>
  );
}

/** A button of the product, pressed when the pointer clicks it. */
export function Button({ kind = 'primary', pressed = false, children, style }: { kind?: 'primary' | 'outline' | 'ghost'; pressed?: boolean; children: ReactNode; style?: CSSProperties }) {
  return (
    <span
      className={`btn btn-${kind}`}
      style={{ fontSize: 18, padding: '10px 18px', transform: `scale(${pressed ? 0.96 : 1})`, filter: pressed ? 'brightness(0.92)' : undefined, ...style }}
    >
      {children}
    </span>
  );
}

/** Whether a click at `at` is being pressed at frame `s`. */
export const pressedAt = (s: number, at: number): boolean => s >= at && s < at + 8;
