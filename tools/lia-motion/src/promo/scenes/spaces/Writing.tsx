/**
 * « Elle propose, tu acceptes. » — Writing (ADR-398), after the product's page and its French
 * labels (`writing.*`): a launch note, the task « Reformuler » and a line of instructions, one
 * click on « Demander à LIA », and the proposal arrives IN the document as tracked changes —
 * struck in red, added in green — with « Initial », « Révision », « Final », « Accepter »,
 * « Modifier » and « Écarter ». The person accepts: the marks resolve into the text and a new
 * version is kept. Every word and name is fictitious.
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { ArrowLeft, ChevronDown, Copy, History, PenLine, Sparkles } from 'lucide-react';
import { COPY } from '../../copy';
import { clamp, easeOut, pop, ramp, SNAPPY, typed } from '../../motion';
import { Button, Stage, SpaceWindow, Toast, pointerAt, pressedAt, toScreen } from './Stage';
import { LEAD, SLOTS, WRITING } from './timeline';

const { typeFrom: TYPE_FROM, typeTo: TYPE_TO, ask: ASK, marks: MARKS, markStep: MARK_STEP, accept: ACCEPT } = WRITING;

/** One run of the text: plain, struck by the proposal, or added by it (the n-th mark). */
type Run = string | { del: string; n: number } | { add: string; n: number };

const PARAGRAPH: Run[] = [
  'Le prototype a passé sa revue vendredi. ',
  { del: 'Nous ouvrons', n: 0 },
  { add: 'Lundi, nous ouvrons', n: 1 },
  ' le pilote à douze familles',
  { del: ' lundi', n: 2 },
  ', avec un guide court et une ligne d’assistance',
  { add: ' dédiée', n: 3 },
  '.',
];
const BULLET: Run[] = ['– Une famille installe-t-elle le kit ', { del: 'seule', n: 4 }, { add: 'sans aide', n: 5 }, ' en moins de vingt minutes ?'];
const TIMELINE: Run[] = [
  'L’équipe ',
  { del: 'collecte', n: 6 },
  { add: 'recueille', n: 7 },
  ' les retours chaque soir et ',
  { del: 'décide de', n: 8 },
  { add: 'arrête', n: 9 },
  ' la prochaine version en fin de semaine.',
];

/** When the n-th mark lands, word after word. */
const markAt = (n: number) => MARKS + n * MARK_STEP;

function Text({ runs, s }: { runs: Run[]; s: number }) {
  const accepted = ramp(s, ACCEPT + 4, 16, easeOut);
  return (
    <>
      {runs.map((run, i) => {
        if (typeof run === 'string') return <span key={i}>{run}</span>;
        const shown = s >= markAt(run.n);
        const land = pop(s, markAt(run.n), SNAPPY);
        if ('del' in run) {
          // Struck once marked; once accepted the struck words leave the line.
          if (accepted >= 1) return null;
          return (
            <span
              key={i}
              style={
                shown
                  ? {
                      color: '#b42318',
                      textDecoration: 'line-through',
                      textDecorationThickness: 2,
                      background: `rgba(220,38,38,${0.14 * land})`,
                      borderRadius: 4,
                      padding: '0 3px',
                      opacity: 1 - accepted,
                    }
                  : undefined
              }
            >
              {run.del}
            </span>
          );
        }
        if (!shown) return null;
        return (
          <span
            key={i}
            style={{
              color: accepted > 0 ? undefined : '#0b6b47',
              background: `rgba(16,163,109,${0.2 * land * (1 - accepted)})`,
              textDecoration: accepted >= 1 ? 'none' : 'underline',
              textDecorationThickness: 2,
              borderRadius: 4,
              padding: accepted >= 1 ? 0 : '0 3px',
              // An inline block drops a leading space (« ligne d’assistance dédiée ») unless told to keep it.
              display: 'inline-block',
              whiteSpace: 'pre-wrap',
              transform: `translateY(${(1 - land) * 6}px)`,
            }}
          >
            {run.add}
          </span>
        );
      })}
    </>
  );
}

function Document({ s }: { s: number }) {
  const saved = s >= ACCEPT + 20;
  return (
    <div className="card" style={{ position: 'absolute', left: 16, top: 150, width: 690, height: 610, borderRadius: 16, padding: '18px 24px', background: '#fbfaf8' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 17, color: '#4b5563' }}>
        <PenLine size={18} color="#00619b" strokeWidth={2.2} />
        <b style={{ color: '#1d2430' }}>Contenu</b>
        <span style={{ flex: 1 }} />
        <span style={{ color: saved ? '#059669' : '#6b7480', fontWeight: saved ? 650 : 400 }}>{saved ? 'Enregistré · version 3' : 'Enregistré'}</span>
      </div>
      <div style={{ marginTop: 16, fontSize: 20, lineHeight: 1.62, color: '#1d2430' }}>
        <div style={{ fontWeight: 700, fontSize: 24 }}>Note de lancement Atlas</div>
        <p style={{ marginTop: 10 }}>
          <Text runs={PARAGRAPH} s={s} />
        </p>
        <div style={{ marginTop: 14, fontWeight: 700 }}>Ce que teste le pilote</div>
        <p style={{ marginTop: 4 }}>
          <Text runs={BULLET} s={s} />
        </p>
        <p>– Le résumé de la semaine est-il lu, et suivi d’effets ?</p>
        <div style={{ marginTop: 14, fontWeight: 700 }}>Calendrier</div>
        <p style={{ marginTop: 4 }}>
          <Text runs={TIMELINE} s={s} />
        </p>
      </div>
    </div>
  );
}

function Select({ label, value, top }: { label: string; value: string; top: number }) {
  return (
    <div style={{ position: 'absolute', left: 722, width: 382, top }}>
      <div style={{ fontSize: 16, fontWeight: 650, color: '#2f3741' }}>{label}</div>
      <div
        style={{ marginTop: 8, height: 46, borderRadius: 10, border: '1px solid #d9d4ca', background: '#fbfaf8', display: 'flex', alignItems: 'center', padding: '0 14px', fontSize: 18, color: '#1d2430' }}
      >
        {value}
        <span style={{ flex: 1 }} />
        <ChevronDown size={18} color="#6b7480" />
      </div>
    </div>
  );
}

function Panel({ s }: { s: number }) {
  const instructions = typed('Plus direct, sans jargon.', s, TYPE_FROM, TYPE_TO);
  const proposal = pop(s, ASK + 10, SNAPPY);
  const waiting = s >= ASK && s < MARKS;
  const accepted = s >= ACCEPT;
  return (
    <>
      <Select label="Tâche" value="Reformuler" top={150} />
      <Select label="Passage" value="Tout le document" top={240} />
      <div style={{ position: 'absolute', left: 722, width: 382, top: 330 }}>
        <div style={{ fontSize: 16, fontWeight: 650, color: '#2f3741' }}>Consignes, ton ou langue</div>
        <div style={{ marginTop: 8, height: 58, borderRadius: 10, border: '1px solid #d9d4ca', background: '#fbfaf8', padding: '12px 14px', fontSize: 18, color: '#1d2430' }}>
          {instructions}
          {s >= TYPE_FROM && s < ASK && <span className="caret" style={{ opacity: Math.floor(s / 16) % 2 === 0 ? 1 : 0 }} />}
        </div>
      </div>
      <div style={{ position: 'absolute', left: 722, top: 434 }}>
        <Button pressed={pressedAt(s, ASK)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <Sparkles size={18} strokeWidth={2.2} /> Demander à LIA
        </Button>
      </div>
      {s >= ASK + 8 && (
        <div
          className="card"
          style={{
            position: 'absolute',
            left: 722,
            width: 382,
            top: 500,
            padding: '14px 16px',
            borderRadius: 14,
            background: '#faf9f6',
            opacity: clamp(proposal * 1.4),
            transform: `translateY(${(1 - proposal) * 14}px)`,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 17, fontWeight: 650, color: '#1d2430' }}>
            <History size={18} color="#00619b" strokeWidth={2.2} /> Historique des propositions
          </div>
          <div style={{ marginTop: 8, fontSize: 16, color: '#4b5563' }}>
            Proposition 1 {waiting ? '· en cours…' : accepted ? '· Acceptée' : ''}
          </div>
          {!waiting && (
            <>
              <div style={{ marginTop: 6, fontSize: 16, lineHeight: 1.4, color: '#2f3741' }}>Phrases resserrées, l’aide rendue explicite.</div>
              <div style={{ marginTop: 10, display: 'flex', gap: 6 }}>
                {['Initial', 'Révision', 'Final'].map((view) => {
                  const on = view === (accepted ? 'Final' : 'Révision');
                  return (
                    <span
                      key={view}
                      style={{ padding: '5px 10px', borderRadius: 8, fontSize: 14, border: `1px solid ${on ? 'rgba(0,97,155,0.4)' : '#e1ddd5'}`, background: on ? 'rgba(0,97,155,0.1)' : 'transparent', color: on ? '#00619b' : '#4b5563', fontWeight: on ? 650 : 500 }}
                    >
                      {view}
                    </span>
                  );
                })}
              </div>
              <div style={{ marginTop: 12, display: 'flex', gap: 8 }}>
                <Button pressed={pressedAt(s, ACCEPT)} style={{ fontSize: 16, padding: '8px 14px' }}>
                  Accepter
                </Button>
                <Button kind="outline" style={{ fontSize: 16, padding: '8px 14px' }}>
                  Modifier
                </Button>
                <Button kind="outline" style={{ fontSize: 16, padding: '8px 14px' }}>
                  Écarter
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}

function Header() {
  return (
    <div style={{ position: 'absolute', left: 28, right: 28, top: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 16, fontWeight: 650, color: '#4b5563' }}>
        <ArrowLeft size={17} color="#7c3aed" strokeWidth={2.4} /> Documents
      </div>
      <div style={{ marginTop: 10, display: 'flex', alignItems: 'center', gap: 12 }}>
        <PenLine size={32} color="#e0782b" strokeWidth={2.2} />
        <span style={{ fontSize: 32, fontWeight: 750, color: '#1d2430' }}>Note de lancement Atlas</span>
        <span style={{ flex: 1 }} />
        <span className="btn btn-primary" style={{ fontSize: 16, padding: '9px 14px' }}>
          Gérer
        </span>
        <span className="btn btn-outline" style={{ fontSize: 16, padding: '9px 14px', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Copy size={16} /> Dupliquer
        </span>
      </div>
      <div style={{ marginTop: 12, display: 'flex', gap: 6 }}>
        <span style={{ padding: '6px 14px', borderRadius: 9, background: 'rgba(0,97,155,0.1)', color: '#00619b', fontWeight: 650, fontSize: 16 }}>Modifier</span>
        <span style={{ padding: '6px 14px', borderRadius: 9, color: '#4b5563', fontSize: 16 }}>Historique</span>
      </div>
    </div>
  );
}

export function Writing() {
  const s = useCurrentFrame() - LEAD;
  const start = { x: 1260, y: 1120 };
  const pointer = s >= ASK - 70 && s < ACCEPT + 60
    ? pointerAt(s, start, [
        { at: ASK, to: toScreen(722 + 92, 434 + 22) },
        // Out of the text while the proposal lands: the empty foot of the document.
        { at: ASK + 70, to: toScreen(430, 700) },
        { at: ACCEPT, to: toScreen(722 + 16 + 46, 667) },
      ])
    : null;
  return (
    <Stage
      s={s}
      length={SLOTS.writing.length}
      icon={PenLine}
      name="Rédaction"
      title={COPY.spaces.writing}
      picture={{ file: 'spaces-writing.jpg', focus: '38% 40%' }}
      clicks={[ASK, ACCEPT]}
      pointer={pointer}
    >
      <SpaceWindow active="writing">
        <Header />
        <Document s={s} />
        <Panel s={s} />
        <Toast s={s} at={ACCEPT + 16} hold={130}>
          Proposition acceptée : la version 3 est enregistrée.
        </Toast>
      </SpaceWindow>
    </Stage>
  );
}
