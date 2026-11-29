/**
 * The illustrated enumeration of a chapter: its headline on the left, its
 * capabilities landing on the beat in a bento grid on the right. A tile stays
 * until the chapter leaves, so the eye can come back to it — the first cut of
 * the film moved one capability per beat and was too fast to read (owner
 * review, 14/11); here one lands every two beats and the grid then holds.
 *
 * The companion stands under the headline and PRESENTS: it looks at each tile
 * as it lands and acknowledges it, then turns back to the viewer, pleased.
 * Tile words are product labels (`apps/web/locales/fr`), data fictitious.
 */
import React, { type ReactNode } from 'react';
import { useCurrentFrame } from 'remotion';
import { BOUNCY, SOFT, clamp, easeIn, easeOut, lerp, pop, ramp } from '../motion';
import { DomainTile, TONES, hexA, type Tone } from './Brand';
import { Kinetic } from './Type';
import { Companion, type CompanionCharacter, type CompanionCue } from './Companion';
import type { Segment } from '../copy';

export type TileArt = (t: number, size: { w: number; h: number }) => ReactNode;

export type Tile = {
  icon: string;
  tone: Tone;
  title: string;
  text?: string;
  col: number;
  row: number;
  cols?: number;
  rows?: number;
  art?: TileArt;
};

export type ChapterSpec = {
  id: string;
  index: number;
  lead: string;
  title: readonly (readonly Segment[] | string)[];
  tiles: readonly Tile[];
  cols: number;
  rows: number;
  /** Frame the chapter starts leaving (its sequence length minus the exit). */
  exit: number;
  /** First tile and spacing, frames (on the beat). */
  first?: number;
  step?: number;
  presenter?: CompanionCharacter;
  /** Title size: long words shrink, never wrap mid-word. */
  titleSize?: number;
};

const GRID = { x: 700, w: 1130, gap: 22, cell: 246 };
const PRESENTER = { x: 120, y: 676, size: 216 };
const PAD = 26;

export function tileTimes(spec: ChapterSpec): number[] {
  const first = spec.first ?? 30;
  const step = spec.step ?? 60;
  return spec.tiles.map((_, i) => first + i * step);
}

function cellBox(spec: ChapterSpec, tile: Tile) {
  const cw = (GRID.w - (spec.cols - 1) * GRID.gap) / spec.cols;
  const height = spec.rows * GRID.cell + (spec.rows - 1) * GRID.gap;
  const top = 540 - height / 2;
  const cols = tile.cols ?? 1;
  const rows = tile.rows ?? 1;
  return {
    x: GRID.x + tile.col * (cw + GRID.gap),
    y: top + tile.row * (GRID.cell + GRID.gap),
    w: cols * cw + (cols - 1) * GRID.gap,
    h: rows * GRID.cell + (rows - 1) * GRID.gap,
  };
}

/** The presenter's script: a look and an acknowledgement for every tile. */
function presenterCues(spec: ChapterSpec): CompanionCue[] {
  const times = tileTimes(spec);
  const eye = { x: PRESENTER.x + PRESENTER.size / 2, y: PRESENTER.y + PRESENTER.size * 0.42 };
  const cues: CompanionCue[] = [
    { at: 0, expression: 'attentive' },
    { at: 0, gaze: { x: 0.15, y: -0.25 } },
  ];
  spec.tiles.forEach((tile, i) => {
    const box = cellBox(spec, tile);
    const dx = box.x + box.w / 2 - eye.x;
    const dy = box.y + box.h / 2 - eye.y;
    cues.push({ at: times[i] - 8, gaze: { x: clamp(dx / 1000, -1, 1) * 0.95, y: clamp(dy / 620, -1, 1) * 0.8 } });
    cues.push(i % 2 === 0 ? { at: times[i] + 6, nod: 0.55 } : { at: times[i] + 4, gesture: 'perk' });
  });
  const last = times[times.length - 1] ?? 0;
  cues.push({ at: last + 70, gaze: { x: 0, y: 0 } });
  cues.push({ at: last + 70, expression: 'joy' });
  return cues;
}

function TileView({ tile, box, t, leave }: { tile: Tile; box: { x: number; y: number; w: number; h: number }; t: number; leave: number }) {
  if (t < -2) return null;
  const p = pop(t, 0, SOFT);
  const icon = pop(t, 5, BOUNCY);
  const fresh = t < 0 ? 0 : Math.exp(-t / 42);
  const [light, deep] = TONES[tile.tone];
  const wide = (tile.cols ?? 1) > 1 && Boolean(tile.art);
  const tall = (tile.rows ?? 1) > 1 && Boolean(tile.art);
  const textW = wide ? Math.min(360, box.w * 0.42) : box.w - PAD * 2;
  const blur = (1 - p) * 12 + leave * 8;
  return (
    <div
      className="bento"
      style={{
        position: 'absolute',
        left: box.x,
        top: box.y,
        width: box.w,
        height: box.h,
        borderRadius: 30,
        overflow: 'hidden',
        background: `linear-gradient(160deg, rgba(255,255,255,${0.1 + fresh * 0.05}), rgba(255,255,255,0.035) 60%), ${hexA(deep, 0.08 + fresh * 0.1)}`,
        border: `1.5px solid ${fresh > 0.02 ? hexA(light, 0.25 + fresh * 0.5) : 'rgba(255,255,255,0.13)'}`,
        boxShadow: `0 28px 60px rgba(0,0,0,0.38), inset 0 1px 0 rgba(255,255,255,0.14), 0 0 ${30 + fresh * 40}px ${hexA(deep, 0.12 + fresh * 0.4)}`,
        opacity: clamp(p * 1.6) * (1 - leave),
        transform: `translateY(${(1 - p) * 38 - leave * 18}px) scale(${0.93 + 0.07 * p})`,
        filter: blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : undefined,
      }}
    >
      {(!tile.art || (tile.rows ?? 1) > 1) && (
        <span className="sym" style={{ position: 'absolute', right: -18, bottom: -34, fontSize: 190, color: hexA(light, 0.07 + fresh * 0.05), pointerEvents: 'none' }}>
          {tile.icon}
        </span>
      )}
      <div style={{ position: 'absolute', left: PAD, top: PAD, width: 54, height: 54, transform: `scale(${0.5 + 0.5 * icon})`, transformOrigin: 'left top' }}>
        <DomainTile icon={tile.icon} tone={tile.tone} size={54} glow={0.35 + fresh * 0.6} style={{ position: 'absolute', left: 0, top: 0 }} />
      </div>
      <div style={{ position: 'absolute', left: PAD, bottom: PAD, width: textW }}>
        <div style={{ fontSize: 30, fontWeight: 760, lineHeight: 1.12, letterSpacing: '-0.01em', color: '#f4f6ff' }}>{tile.title}</div>
        {tile.text && (
          <div style={{ marginTop: 8, fontSize: 21.5, fontWeight: 520, lineHeight: 1.3, color: '#b4bedc' }}>{tile.text}</div>
        )}
      </div>
      {tile.art && (
        <div
          style={
            wide
              ? { position: 'absolute', left: PAD * 2 + textW, top: PAD, right: PAD, bottom: PAD, display: 'flex', alignItems: 'center', justifyContent: 'center' }
              : tall
                ? { position: 'absolute', left: PAD, right: PAD, bottom: PAD, top: box.h * 0.42, display: 'flex', alignItems: 'center', justifyContent: 'center' }
                : { position: 'absolute', right: PAD, top: PAD, display: 'flex' }
          }
        >
          {tile.art(Math.max(0, t), wide ? { w: box.w - textW - PAD * 3, h: box.h - PAD * 2 } : { w: box.w - PAD * 2, h: box.h * 0.58 - PAD })}
        </div>
      )}
    </div>
  );
}

export function Chapter({ spec }: { spec: ChapterSpec }) {
  const f = useCurrentFrame();
  const times = tileTimes(spec);
  const out = ramp(f, spec.exit, 26, easeIn);
  const drift = lerp(1, 1.018, ramp(f, 0, spec.exit, easeOut));
  const titleSize = spec.titleSize ?? 96;
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        transform: `scale(${drift * (1 + out * 0.05)})`,
        transformOrigin: '50% 50%',
        opacity: 1 - clamp(out * 1.3 - 0.3),
      }}
    >
      <Kinetic frame={f} start={0} text={`${String(spec.index).padStart(2, '0')} / 06`} x={112} y={232} size={26} weight={700} color="#8d99c7" stagger={2} style={{ letterSpacing: '0.12em' }} />
      <Kinetic frame={f} start={4} text={spec.lead} x={110} y={286} size={44} weight={680} color="#c7cfea" stagger={3} />
      {spec.title.map((line, i) => (
        <Kinetic key={i} frame={f} start={14 + i * 8} text={line} x={106} y={360 + i * titleSize * 1.06} size={titleSize} slam />
      ))}
      {spec.tiles.map((tile, i) => (
        <TileView key={i} tile={tile} box={cellBox(spec, tile)} t={f - times[i]} leave={ramp(f, spec.exit + i * 2, 18, easeIn)} />
      ))}
      {spec.presenter && (
        <div
          style={{
            position: 'absolute',
            left: PRESENTER.x,
            top: PRESENTER.y,
            opacity: ramp(f, 10, 14),
            transform: `translateY(${(1 - pop(f, 10, BOUNCY)) * 240}px)`,
          }}
        >
          <Companion id={`presenter-${spec.id}`} character={spec.presenter} frame={f} size={PRESENTER.size} cues={presenterCues(spec)} />
        </div>
      )}
    </div>
  );
}
