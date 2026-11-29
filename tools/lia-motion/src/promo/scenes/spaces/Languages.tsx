/**
 * « Parle italien, pour de vrai. » — the Language Quarter (ADR-396), after the product's page and
 * its French labels (`languageQuarter.*`): an Italian session at A2, the situation « Commander au
 * café », Giulia the barista greets, the person orders in their own words, the mistake is shown
 * where it was made with its correction, and the word joins the « Carnet », which brings it back
 * before it is forgotten. Every name and word is fictitious.
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { BookOpen, Coffee, Languages as LanguagesIcon, Send } from 'lucide-react';
import { COPY } from '../../copy';
import { clamp, pop, ramp, SNAPPY, typed } from '../../motion';
import { Button, Chip, PageHead, Stage, SpaceWindow, Steps, pointerAt, pressedAt, toScreen } from './Stage';
import { LANGUAGES, LEAD, SLOTS } from './timeline';

const { greet: GREET, typeFrom: TYPE_FROM, typeTo: TYPE_TO, send: SEND, correct: CORRECT, answer: ANSWER, notebook: NOTEBOOK } = LANGUAGES;

const GIULIA = 'Buongiorno! Cosa prende?';
const ORDER_BEFORE = 'Vorrei un cappuccino e ';
const MISTAKE = 'una cornetto';
const ORDER_AFTER = ', per favore.';
const ANSWERED = 'Certo! Un cappuccino e un cornetto. Altro?';

/** The flag of the language practised, drawn as the application's flag chip draws it. */
function ItFlag() {
  return (
    <span style={{ display: 'inline-flex', width: 30, height: 20, borderRadius: 4, overflow: 'hidden', boxShadow: '0 0 0 1px rgba(0,0,0,0.08)' }}>
      <span style={{ flex: 1, background: '#009246' }} />
      <span style={{ flex: 1, background: '#f8f8f6' }} />
      <span style={{ flex: 1, background: '#ce2b37' }} />
    </span>
  );
}

function Tabs({ s }: { s: number }) {
  const added = s >= NOTEBOOK + 40;
  const bump = 1 + 0.2 * (1 - ramp(s, NOTEBOOK + 40, 14));
  return (
    <div style={{ position: 'absolute', left: 16, top: 112, display: 'flex', gap: 8, alignItems: 'center' }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '9px 14px', borderRadius: 12, background: 'rgba(0,97,155,0.12)', border: '1px solid rgba(0,97,155,0.3)', fontSize: 17, fontWeight: 650, color: '#00619b' }}>
        <ItFlag /> A2
      </span>
      {['Pratiquer', 'Carnet', 'Progrès', 'Historique'].map((tab) => {
        const on = tab === 'Pratiquer';
        return (
          <span
            key={tab}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '9px 16px', borderRadius: 12, border: `1px solid ${on ? 'rgba(0,97,155,0.35)' : '#e1ddd5'}`, background: on ? '#fbfaf8' : 'rgba(255,255,255,0.5)', fontSize: 17, fontWeight: on ? 650 : 500, color: on ? '#00619b' : '#2f3741' }}
          >
            {tab}
            {tab === 'Carnet' && added && (
              <span style={{ fontSize: 13, fontWeight: 700, color: '#fff', background: '#059669', borderRadius: 999, padding: '1px 7px', transform: `scale(${bump})` }}>+1</span>
            )}
          </span>
        );
      })}
    </div>
  );
}

function Line({ who, mine, s, at, top, children }: { who: string; mine?: boolean; s: number; at: number; top: number; children: React.ReactNode }) {
  if (s < at) return null;
  const show = pop(s, at, SNAPPY);
  return (
    <div style={{ position: 'absolute', top, left: mine ? undefined : 28, right: mine ? 28 : undefined, maxWidth: 600, textAlign: mine ? 'right' : 'left', opacity: clamp(show * 1.4), transform: `translateY(${(1 - show) * 12}px)` }}>
      <div style={{ fontSize: 14, fontWeight: 650, color: '#6b7480', marginBottom: 6 }}>{who}</div>
      <div
        style={{ display: 'inline-block', padding: '12px 16px', borderRadius: mine ? '18px 4px 18px 18px' : '4px 18px 18px 18px', background: mine ? '#00619b' : '#efece6', color: mine ? '#fff' : '#1d2430', fontSize: 21, lineHeight: 1.4, textAlign: 'left' }}
      >
        {children}
      </div>
    </div>
  );
}

function Conversation({ s }: { s: number }) {
  const draft = s < SEND ? typed(`${ORDER_BEFORE}${MISTAKE}${ORDER_AFTER}`, s, TYPE_FROM, TYPE_TO) : '';
  const fix = pop(s, CORRECT, SNAPPY);
  const marked = s >= CORRECT;
  return (
    <div className="card" style={{ position: 'absolute', left: 16, width: 700, top: 236, height: 470, borderRadius: 16, background: '#fbfaf8' }}>
      <div style={{ position: 'absolute', left: 22, right: 22, top: 14, display: 'flex', alignItems: 'center', gap: 10, fontSize: 18, fontWeight: 650, color: '#1d2430' }}>
        <Coffee size={19} color="#00619b" strokeWidth={2.2} /> Commander au café
        <span style={{ flex: 1 }} />
        <Chip value="Caffè Roma" />
      </div>
      <Line who="Giulia · barista" s={s} at={GREET} top={62}>
        {typed(GIULIA, s, GREET, GREET + 30)}
      </Line>
      <Line who="Toi" mine s={s} at={SEND} top={150}>
        {ORDER_BEFORE}
        <span style={{ textDecoration: marked ? 'underline wavy #fbbf24' : undefined, textUnderlineOffset: 5 }}>{MISTAKE}</span>
        {ORDER_AFTER}
      </Line>
      {marked && (
        <div
          style={{
            position: 'absolute',
            right: 28,
            top: 238,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '9px 14px',
            borderRadius: 12,
            background: 'rgba(217,119,6,0.12)',
            border: '1px solid rgba(217,119,6,0.35)',
            fontSize: 17,
            color: '#92400e',
            opacity: clamp(fix * 1.4),
            transform: `scale(${0.9 + 0.1 * fix})`,
            transformOrigin: '100% 0',
          }}
        >
          <b>un cornetto</b> · « cornetto » est masculin
        </div>
      )}
      <Line who="Giulia · barista" s={s} at={ANSWER} top={300}>
        {typed(ANSWERED, s, ANSWER, ANSWER + 34)}
      </Line>
      <div style={{ position: 'absolute', left: 22, right: 22, bottom: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
        <div style={{ flex: 1, height: 48, borderRadius: 12, border: '1px solid #d9d4ca', background: '#fbfaf8', display: 'flex', alignItems: 'center', padding: '0 14px', fontSize: 18, color: draft ? '#1d2430' : '#9aa1aa', overflow: 'hidden', whiteSpace: 'nowrap' }}>
          {draft || 'Ta réponse, en italien'}
          {s >= TYPE_FROM && s < SEND && <span className="caret" style={{ opacity: Math.floor(s / 16) % 2 === 0 ? 1 : 0 }} />}
        </div>
        <Button pressed={pressedAt(s, SEND)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <Send size={17} /> Répondre
        </Button>
      </div>
    </div>
  );
}

/** The word the session keeps: it flies into the notebook, which brings it back tomorrow. */
function NotebookCard({ s }: { s: number }) {
  if (s < NOTEBOOK) return null;
  const show = pop(s, NOTEBOOK, SNAPPY);
  return (
    <div
      className="card"
      style={{
        position: 'absolute',
        left: 732,
        width: 372,
        top: 236,
        padding: '18px 20px',
        borderRadius: 16,
        background: '#fbfaf8',
        boxShadow: '0 20px 50px rgba(20,30,50,0.18)',
        opacity: clamp(show * 1.4),
        transform: `translateX(${(1 - show) * 40}px) rotate(${(1 - show) * 3}deg)`,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 17, fontWeight: 700, color: '#1d2430' }}>
        <BookOpen size={19} color="#059669" strokeWidth={2.2} /> Carnet
      </div>
      <div style={{ marginTop: 14, fontSize: 28, fontWeight: 750, color: '#1d2430' }}>il cornetto</div>
      <div style={{ marginTop: 4, fontSize: 19, color: '#4b5563' }}>le croissant</div>
      <div style={{ marginTop: 14, display: 'inline-flex', padding: '6px 12px', borderRadius: 999, background: 'rgba(5,150,105,0.12)', color: '#047857', fontSize: 15, fontWeight: 650 }}>
        Revient demain
      </div>
    </div>
  );
}

export function Languages() {
  const s = useCurrentFrame() - LEAD;
  const pointer =
    s >= SEND - 70 && s < SEND + 50
      ? pointerAt(s, { x: 1260, y: 1120 }, [{ at: SEND, to: toScreen(16 + 700 - 22 - 76, 54 + 236 + 470 - 14 - 24) }])
      : null;
  return (
    <Stage
      s={s}
      length={SLOTS.languages.length}
      icon={LanguagesIcon}
      name="Quartier des langues"
      title={COPY.spaces.languages}
      picture={{ file: 'spaces-languages.jpg', focus: '38% 55%' }}
      clicks={[SEND]}
      pointer={pointer}
    >
      <SpaceWindow active="growth">
        <PageHead icon={LanguagesIcon} title="Quartier des langues" intro="Pratique une langue dans des situations du quotidien, garde ce que tu apprends." />
        <Tabs s={s} />
        <Steps steps={['Préparer', 'Pratiquer', 'Bilan']} current={1} top={170} />
        <div style={{ position: 'absolute', left: 0, top: 54 }}>
          <Conversation s={s} />
          <NotebookCard s={s} />
        </div>
      </SpaceWindow>
    </Stage>
  );
}
