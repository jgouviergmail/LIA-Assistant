/**
 * « Ce soir, à l'écran. » — Media (ADR-401), after the product's page and its French labels
 * (`media.*`): tonight's programmes in « Soirée », the person keeps a film « À voir », asks
 * « Me le rappeler », then turns to « Cinéma », the films in theatres. The pictures are the
 * stills generated for the public captures, copied by `npm run assets` from
 * `apps/web/e2e/capture/media-stills` with their manifest (model, prompts, hashes): every title,
 * channel and person is invented.
 */
import React from 'react';
import { Img, staticFile, useCurrentFrame } from 'remotion';
import { BellRing, Calendar, ChevronDown, Clapperboard, Star, Tv } from 'lucide-react';
import { COPY } from '../../copy';
import { clamp, easeInOut, easeOut, pop, ramp, SNAPPY } from '../../motion';
import { Button, PageHead, Stage, SpaceWindow, Toast, pointerAt, pressedAt, toScreen } from './Stage';
import { LEAD, MEDIA, SLOTS } from './timeline';

const { star: STAR, remind: REMIND, cinema: CINEMA } = MEDIA;

type Programme = { still: string; channel: string; title: string; line: string; time: string; genre: string; extra?: string };

const PROGRAMMES: Programme[] = [
  { still: 'tv-long-way-home.jpg', channel: 'Canal Nord', title: 'Le long chemin du retour', line: 'Un homme revient dans la ville de son enfance.', time: '20:50 – 22:40', genre: 'Film', extra: '★ 7,4/10' },
  { still: 'tv-villages-south.jpg', channel: 'Horizon', title: 'Villages du Sud', line: 'Des villages perchés et ceux qui les font vivre.', time: '21:00 – 22:00', genre: 'Documentaire' },
  { still: 'tv-night-inquiries.jpg', channel: 'Rivage', title: 'Enquêtes de nuit', line: 'Saison 2, épisode 4 : une affaire classée rouverte.', time: '21:05 – 22:00', genre: 'Série', extra: 'Nouveau' },
  { still: 'tv-great-kitchen.jpg', channel: 'Atlas TV', title: 'La grande cuisine', line: 'Huit cuisiniers, une cuisine, une finale.', time: '21:10 – 22:40', genre: 'Divertissement' },
];

/** The posters carry their title, printed in the picture: the caption is that title, as cinemas show it. */
const POSTERS = [
  ['film-overture.jpg', 'Overture'],
  ['film-glass-harbour.jpg', 'Glass Harbour'],
  ['film-northern-lights-express.jpg', 'Northern Lights Express'],
  ['film-paper-kites.jpg', 'Paper Kites'],
  ['film-summit.jpg', 'Summit'],
  ['film-last-call-blue-room.jpg', 'Last Call at the Blue Room'],
  ['film-tidewater.jpg', 'Tidewater'],
  ['film-wild-ponies.jpg', 'Wild Ponies'],
  ['film-second-spring.jpg', 'Second Spring'],
  ['film-signal-lost.jpg', 'Signal Lost'],
  ['film-the-quiet-orchard.jpg', 'The Quiet Orchard'],
  ['film-the-recipe.jpg', 'The Recipe'],
] as const;
const POSTER_W = 166;
const POSTER_H = 246;
const PER_ROW = 6;

/** Card geometry inside the content (below the bar). */
const GRID_TOP = 196;
const CARD_W = 530;
const CARD_H = 250;
const cardAt = (i: number) => ({ left: 16 + (i % 2) * (CARD_W + 28), top: GRID_TOP + Math.floor(i / 2) * (CARD_H + 18) });

function ProgrammeCard({ p, i, s }: { p: Programme; i: number; s: number }) {
  const { left, top } = cardAt(i);
  const enter = pop(s, 16 + i * 8, SNAPPY);
  const first = i === 0;
  const starred = first && s >= STAR;
  const starPop = first ? pop(s, STAR, SNAPPY) : 0;
  const reminded = first && s >= REMIND;
  return (
    <div
      className="card"
      style={{
        position: 'absolute',
        left,
        top,
        width: CARD_W,
        height: CARD_H,
        borderRadius: 16,
        overflow: 'hidden',
        background: '#fbfaf8',
        display: 'flex',
        opacity: clamp(enter * 1.4),
        transform: `translateY(${(1 - enter) * 24}px)`,
      }}
    >
      <div style={{ width: 200, height: '100%', position: 'relative', flexShrink: 0 }}>
        <Img src={staticFile(`promo/media-stills/${p.still}`)} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
      </div>
      <div style={{ flex: 1, padding: '14px 16px', position: 'relative' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 15, color: '#4b5563' }}>
          <Tv size={16} color="#2f80c4" strokeWidth={2.2} /> {p.channel}
        </div>
        <Star
          size={24}
          strokeWidth={2.2}
          color={starred ? '#d97706' : '#4b5563'}
          fill={starred ? '#fbbf24' : 'none'}
          style={{ position: 'absolute', right: 14, top: 12, transform: `scale(${1 + 0.35 * Math.sin(Math.PI * clamp(starPop))})` }}
        />
        <div style={{ marginTop: 8, fontSize: 21, fontWeight: 700, color: '#1d2430', lineHeight: 1.2 }}>{p.title}</div>
        <div style={{ marginTop: 6, fontSize: 15, lineHeight: 1.35, color: '#4b5563' }}>{p.line}</div>
        <div style={{ marginTop: 10, display: 'flex', alignItems: 'center', gap: 8, fontSize: 15, color: '#1d2430' }}>
          <b>{p.time}</b>
          <span style={{ padding: '2px 8px', borderRadius: 999, border: '1px solid #e1ddd5', fontSize: 13 }}>{p.genre}</span>
          {p.extra && <span style={{ fontSize: 14, color: p.extra === 'Nouveau' ? '#00619b' : '#4b5563', fontWeight: 600 }}>{p.extra}</span>}
        </div>
        {first && (
          <div style={{ position: 'absolute', left: 16, bottom: 14 }}>
            <span
              className={`btn ${reminded ? 'btn-ghost' : 'btn-outline'}`}
              style={{
                fontSize: 15,
                padding: '7px 12px',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 7,
                color: reminded ? '#047857' : undefined,
                transform: `scale(${pressedAt(s, REMIND) ? 0.96 : 1})`,
              }}
            >
              <BellRing size={16} strokeWidth={2.2} /> {reminded ? 'Rappel à 20 h 45' : 'Me le rappeler'}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

function Posters({ s }: { s: number }) {
  return (
    <>
      {POSTERS.map(([file, title], i) => {
        const enter = pop(s, CINEMA + 10 + i * 5, SNAPPY);
        const left = 16 + (i % PER_ROW) * (POSTER_W + 15);
        const top = GRID_TOP - 16 + Math.floor(i / PER_ROW) * (POSTER_H + 48);
        return (
          <div key={file} style={{ position: 'absolute', left, top, width: POSTER_W, opacity: clamp(enter * 1.4), transform: `translateY(${(1 - enter) * 30}px)` }}>
            <div className="card" style={{ position: 'relative', width: POSTER_W, height: POSTER_H, borderRadius: 14, overflow: 'hidden' }}>
              <Img src={staticFile(`promo/media-stills/${file}`)} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
            </div>
            <div style={{ marginTop: 6, fontSize: 15, lineHeight: 1.3, fontWeight: 650, color: '#1d2430' }}>{title}</div>
          </div>
        );
      })}
    </>
  );
}

function Toolbar({ s }: { s: number }) {
  const cinema = s >= CINEMA;
  const tabs = cinema ? ['À l’affiche', 'Prochainement', 'Ma liste'] : ['En direct', 'Soirée', 'Journée', 'Grille'];
  const active = cinema ? 'À l’affiche' : 'Soirée';
  return (
    <div style={{ position: 'absolute', left: 16, right: 16, top: 112, display: 'flex', alignItems: 'center', gap: 8 }}>
      {tabs.map((tab) => {
        const on = tab === active;
        return (
          <span
            key={tab}
            style={{ padding: '10px 20px', borderRadius: 12, fontSize: 18, border: `1px solid ${on ? 'rgba(0,97,155,0.35)' : '#e1ddd5'}`, background: on ? 'rgba(0,97,155,0.12)' : 'rgba(255,255,255,0.5)', color: on ? '#00619b' : '#2f3741', fontWeight: on ? 650 : 500 }}
          >
            {tab}
          </span>
        );
      })}
      {!cinema && (
        <span style={{ marginLeft: 8, display: 'inline-flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderRadius: 12, border: '1px solid #e1ddd5', fontSize: 17, color: '#1d2430' }}>
          <Calendar size={17} /> Aujourd’hui <ChevronDown size={16} />
        </span>
      )}
    </div>
  );
}

function Switch({ s }: { s: number }) {
  const cinema = s >= CINEMA;
  return (
    <span style={{ display: 'inline-flex', padding: 4, gap: 4, borderRadius: 12, background: 'rgba(31,41,55,0.06)' }}>
      {[
        ['TV', Tv],
        ['Cinéma', Clapperboard],
      ].map(([label, Icon]) => {
        const on = (label === 'Cinéma') === cinema;
        const Glyph = Icon as typeof Tv;
        return (
          <span
            key={label as string}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 7,
              padding: '8px 14px',
              borderRadius: 9,
              fontSize: 17,
              fontWeight: on ? 650 : 500,
              color: on ? '#00619b' : '#4b5563',
              background: on ? '#fbfaf8' : 'transparent',
              boxShadow: on ? '0 2px 8px rgba(0,0,0,0.08)' : undefined,
              transform: `scale(${label === 'Cinéma' && pressedAt(s, CINEMA) ? 0.95 : 1})`,
            }}
          >
            <Glyph size={17} strokeWidth={2.2} /> {label as string}
          </span>
        );
      })}
    </span>
  );
}

export function Media() {
  const s = useCurrentFrame() - LEAD;
  const tv = 1 - ramp(s, CINEMA, 16, easeInOut);
  const first = cardAt(0);
  const pointer =
    s >= STAR - 70 && s < CINEMA + 60
      ? pointerAt(s, { x: 1260, y: 1120 }, [
          { at: STAR, to: toScreen(first.left + CARD_W - 26, first.top + 24) },
          { at: REMIND, to: toScreen(first.left + 200 + 16 + 74, first.top + CARD_H - 32) },
          { at: CINEMA, to: toScreen(1120 - 28 - 70, 40) },
        ])
      : null;
  return (
    <Stage
      s={s}
      length={SLOTS.media.length}
      icon={Clapperboard}
      name="Média"
      title={COPY.spaces.media}
      picture={{ file: 'spaces-media.jpg', focus: '58% 32%' }}
      clicks={[STAR, REMIND, CINEMA]}
      pointer={pointer}
    >
      <SpaceWindow active="media">
        <PageHead
          icon={Clapperboard}
          title="Média"
          intro="Le programme TV de ton pays et les films au cinéma, au même endroit."
          aside={<Switch s={s} />}
        />
        <Toolbar s={s} />
        <div style={{ opacity: tv }}>{tv > 0 && PROGRAMMES.map((p, i) => <ProgrammeCard key={p.title} p={p} i={i} s={s} />)}</div>
        {s >= CINEMA && (
          <div style={{ opacity: ramp(s, CINEMA, 14, easeOut) }}>
            <Posters s={s} />
          </div>
        )}
        <Toast s={s} at={STAR + 10} hold={100}>
          « Le long chemin du retour » est dans ta liste à voir.
        </Toast>
        <Toast s={s} at={REMIND + 10} hold={110}>
          Je te le rappelle à 20 h 45, cinq minutes avant.
        </Toast>
      </SpaceWindow>
    </Stage>
  );
}
