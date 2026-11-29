/**
 * « Une chose. Rien d'autre. » — Focus (ADR-392), after the product's page and its French labels
 * (`focus.*`): one task, its timer running (time-lapsed here), a session shared with two
 * connections who see who takes part and never the task, then « J'ai fini pour le moment » and
 * « Mon bilan ». Every name and word is fictitious.
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { Check, Pause, Timer, Users } from 'lucide-react';
import { COPY } from '../../copy';
import { clamp, easeInOut, pop, ramp, SNAPPY } from '../../motion';
import { Button, PageHead, Stage, SpaceWindow, Steps, pointerAt, pressedAt, toScreen } from './Stage';
import { FOCUS, LEAD, SLOTS } from './timeline';

const { runFrom: RUN_FROM, runTo: RUN_TO, done: DONE, people: JOINED } = FOCUS;

const MINUTES = 25;
const PEOPLE: Array<[string, string, string]> = [
  ['SD', 'Sam · organise', '#c026d3'],
  ['AD', 'Toi', '#ea580c'],
  ['CD', 'Camille', '#dc2626'],
];

function Ring({ s }: { s: number }) {
  const elapsed = ramp(s, RUN_FROM, RUN_TO - RUN_FROM, easeInOut);
  const left = Math.max(0, Math.round(MINUTES * 60 * (1 - elapsed)));
  const label = `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`;
  const r = 104;
  const c = 2 * Math.PI * r;
  return (
    <div style={{ position: 'absolute', left: 40, top: 120, width: 250, height: 250 }}>
      <svg width="250" height="250" viewBox="0 0 250 250">
        <circle cx="125" cy="125" r={r} fill="none" stroke="rgba(0,97,155,0.14)" strokeWidth="18" />
        <circle
          cx="125"
          cy="125"
          r={r}
          fill="none"
          stroke="#00619b"
          strokeWidth="18"
          strokeLinecap="round"
          strokeDasharray={`${c * (1 - elapsed)} ${c}`}
          transform="rotate(-90 125 125)"
        />
      </svg>
      <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
        <span style={{ fontSize: 56, fontWeight: 750, color: '#1d2430', fontVariantNumeric: 'tabular-nums' }}>{label}</span>
        <span style={{ fontSize: 16, color: '#4b5563' }}>Temps restant</span>
      </div>
    </div>
  );
}

function Session({ s }: { s: number }) {
  // The recap takes the session's place: the session leaves as it arrives.
  const covered = ramp(s, DONE + 8, 14);
  if (covered >= 1) return null;
  return (
    <div className="card" style={{ position: 'absolute', left: 16, width: 720, top: 184, height: 470, borderRadius: 16, background: '#fbfaf8', opacity: 1 - covered }}>
      <div style={{ position: 'absolute', left: 24, top: 18, display: 'flex', alignItems: 'center', gap: 10, fontSize: 21, fontWeight: 700, color: '#1d2430' }}>
        <Timer size={22} color="#00619b" strokeWidth={2.2} /> Un moment pour avancer
      </div>
      <Ring s={s} />
      <div style={{ position: 'absolute', left: 330, top: 180, right: 24 }}>
        <div style={{ fontSize: 24, fontWeight: 700, color: '#1d2430' }}>Rédiger l’introduction du projet</div>
        <div style={{ marginTop: 22, display: 'flex', gap: 10 }}>
          <Button pressed={pressedAt(s, DONE)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <Check size={18} strokeWidth={2.6} /> J’ai fini pour le moment
          </Button>
          <Button kind="outline" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <Pause size={18} /> Pause
          </Button>
        </div>
      </div>
    </div>
  );
}

function Together({ s }: { s: number }) {
  return (
    <div className="card" style={{ position: 'absolute', left: 752, width: 352, top: 184, height: 470, borderRadius: 16, padding: '18px 20px', background: '#fbfaf8' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 18, fontWeight: 700, color: '#1d2430' }}>
        <Users size={19} color="#7c3aed" strokeWidth={2.2} /> Se concentrer ensemble
      </div>
      <div style={{ marginTop: 8, fontSize: 15, lineHeight: 1.4, color: '#4b5563' }}>Une fin commune, chacun sur sa tâche : on voit qui participe, jamais ce que tu fais.</div>
      <div style={{ marginTop: 16, fontSize: 16, color: '#1d2430' }}>
        Fin commune : <b>10 h 25</b>
      </div>
      <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {PEOPLE.map(([initials, name, tone], i) => {
          const show = pop(s, JOINED[i], SNAPPY);
          return (
            <span key={name} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 17, color: '#1d2430', opacity: clamp(show * 1.4), transform: `translateX(${(1 - show) * 16}px)` }}>
              <span style={{ width: 34, height: 34, borderRadius: 999, background: tone, color: '#fff', fontSize: 13, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{initials}</span>
              {name}
            </span>
          );
        })}
      </div>
    </div>
  );
}

function Recap({ s }: { s: number }) {
  if (s < DONE + 8) return null;
  const show = pop(s, DONE + 8, SNAPPY);
  return (
    <div
      className="card"
      style={{
        position: 'absolute',
        left: 16,
        width: 720,
        top: 184,
        height: 470,
        borderRadius: 16,
        padding: '26px 28px',
        background: '#fbfaf8',
        boxShadow: '0 24px 60px rgba(20,30,50,0.2)',
        opacity: clamp(show * 1.4),
        transform: `translateY(${(1 - show) * 24}px)`,
        zIndex: 10,
      }}
    >
      <div style={{ fontSize: 22, fontWeight: 700, color: '#1d2430' }}>Mon bilan</div>
      <div style={{ position: 'absolute', left: 28, right: 28, top: 84, bottom: 28, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 16, textAlign: 'center' }}>
        <span style={{ width: 84, height: 84, borderRadius: 999, background: 'rgba(16,185,129,0.16)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Check size={46} color="#059669" strokeWidth={2.6} />
        </span>
        <div style={{ fontSize: 27, fontWeight: 700, color: '#065f46' }}>J’ai terminé ce que je souhaitais</div>
        <div style={{ fontSize: 21, color: '#2f3741' }}>
          <b>Prochain pas :</b> relire l’introduction avec Sam.
        </div>
        <div style={{ fontSize: 17, color: '#6b7480' }}>25 min · séance partagée avec Sam et Camille</div>
      </div>
    </div>
  );
}

export function Focus() {
  const s = useCurrentFrame() - LEAD;
  const pointer = s >= DONE - 70 && s < DONE + 50 ? pointerAt(s, { x: 1260, y: 1120 }, [{ at: DONE, to: toScreen(16 + 330 + 130, 184 + 180 + 30 + 22 + 22) }]) : null;
  return (
    <Stage
      s={s}
      length={SLOTS.focus.length}
      icon={Timer}
      name="Concentration"
      title={COPY.spaces.focus}
      picture={{ file: 'spaces-focus.jpg', focus: '62% 50%' }}
      clicks={[DONE]}
      pointer={pointer}
    >
      <SpaceWindow active="growth">
        <PageHead icon={Timer} title="Concentration" intro="Choisis une chose à faire, accorde-lui un temps dédié, puis fais le point." />
        <Steps steps={['Préparer', 'Se concentrer', 'Faire le point']} current={1} top={112} s={s} advanceAt={DONE} />
        <Session s={s} />
        <Together s={s} />
        <Recap s={s} />
      </SpaceWindow>
    </Stage>
  );
}
