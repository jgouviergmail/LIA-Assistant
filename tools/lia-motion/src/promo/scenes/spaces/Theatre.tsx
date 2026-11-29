/**
 * « Répète avant le vrai. » — the Theatre (ADR-396), after the product's page and its French
 * labels (`theatre.*`): the exercise « Protéger mon vendredi » (setting a boundary), LIA plays
 * Morgan, the person answers in their own words, asks « Demander le bilan », and the review sets
 * « Tes mots » beside the « Formulation proposée », names the « Prochain objectif
 * d'entraînement » and offers its two next steps (`theatre.review_details.your_words`,
 * `theatre.saved.choose`, `theatre.saved.continue`). A rehearsal is not a conversation: it feeds
 * neither memories nor journals. Every name and word is fictitious.
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { Drama, Send, Sparkles, Target } from 'lucide-react';
import { COPY } from '../../copy';
import { clamp, pop, ramp, SNAPPY, typed } from '../../motion';
import { Button, Chip, PageHead, Stage, SpaceWindow, Steps, pointerAt, pressedAt, toScreen } from './Stage';
import { LEAD, SLOTS, THEATRE } from './timeline';

const { asked: ASKED, typeFrom: TYPE_FROM, typeTo: TYPE_TO, send: SEND, pushback: PUSHBACK, review: REVIEW, coach: COACH } = THEATRE;

const ACTOR = 'Tu pourrais me boucler le rapport client pour vendredi ?';
const REPLY = 'Vendredi est déjà pris par le rapport convenu.';
const PUSH = 'C’est vraiment urgent, tu sais…';
const SUGGESTED = '« Je vois que c’est important. Vendredi reste réservé au rapport convenu ; je peux t’aider lundi matin. »';

function Bubble({ who, text, mine, s, at, top }: { who: string; text: string; mine?: boolean; s: number; at: number; top: number }) {
  if (s < at) return null;
  const show = pop(s, at, SNAPPY);
  return (
    <div
      style={{
        position: 'absolute',
        top,
        left: mine ? undefined : 40,
        right: mine ? 40 : undefined,
        maxWidth: 560,
        opacity: clamp(show * 1.4),
        transform: `translateY(${(1 - show) * 12}px)`,
        textAlign: mine ? 'right' : 'left',
      }}
    >
      <div style={{ fontSize: 14, fontWeight: 650, color: '#6b7480', marginBottom: 6 }}>{who}</div>
      <div
        style={{
          display: 'inline-block',
          padding: '12px 16px',
          borderRadius: mine ? '18px 4px 18px 18px' : '4px 18px 18px 18px',
          background: mine ? '#00619b' : '#efece6',
          color: mine ? '#fff' : '#1d2430',
          fontSize: 21,
          lineHeight: 1.4,
          textAlign: 'left',
        }}
      >
        {mine ? text : typed(text, s, at, at + 36)}
      </div>
    </div>
  );
}

function Dialogue({ s }: { s: number }) {
  const draft = s < SEND ? typed(REPLY, s, TYPE_FROM, TYPE_TO) : '';
  // The written review covers the dialogue: what it covers leaves as it arrives.
  const covered = ramp(s, COACH, 14);
  if (covered >= 1) return null;
  return (
    <div className="card" style={{ position: 'absolute', left: 16, right: 16, top: 236, height: 470, borderRadius: 16, background: '#fbfaf8', opacity: 1 - covered }}>
      <div style={{ position: 'absolute', left: 22, top: 14, fontSize: 17, fontWeight: 650, color: '#1d2430', display: 'flex', alignItems: 'center', gap: 8 }}>
        <Drama size={18} color="#00619b" strokeWidth={2.2} /> Dialogue de répétition
      </div>
      <Bubble who="Morgan · joué par LIA" text={ACTOR} s={s} at={ASKED} top={60} />
      <Bubble who="Toi" text={REPLY} mine s={s} at={SEND} top={160} />
      <Bubble who="Morgan · joué par LIA" text={PUSH} s={s} at={PUSHBACK} top={260} />
      <div style={{ position: 'absolute', left: 22, right: 22, bottom: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
        <div style={{ flex: 1, height: 48, borderRadius: 12, border: '1px solid #d9d4ca', background: '#fbfaf8', display: 'flex', alignItems: 'center', padding: '0 14px', fontSize: 18, color: draft ? '#1d2430' : '#9aa1aa' }}>
          {draft || 'Ta réponse'}
          {s >= TYPE_FROM && s < SEND && <span className="caret" style={{ opacity: Math.floor(s / 16) % 2 === 0 ? 1 : 0 }} />}
        </div>
        <Button pressed={pressedAt(s, SEND)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <Send size={17} /> Répondre
        </Button>
        <Button kind="outline" pressed={pressedAt(s, REVIEW)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <Sparkles size={17} /> Demander le bilan
        </Button>
      </div>
    </div>
  );
}

function Coach({ s }: { s: number }) {
  if (s < COACH) return null;
  const show = pop(s, COACH, SNAPPY);
  const goal = pop(s, COACH + 40, SNAPPY);
  const next = pop(s, COACH + 64, SNAPPY);
  const label = (color: string): React.CSSProperties => ({ fontSize: 15, fontWeight: 700, letterSpacing: '0.06em', color });
  return (
    <div
      className="card"
      style={{
        position: 'absolute',
        left: 16,
        right: 16,
        top: 236,
        height: 470,
        borderRadius: 16,
        padding: '22px 26px',
        background: '#fbfaf8',
        boxShadow: '0 24px 60px rgba(20,30,50,0.22)',
        opacity: clamp(show * 1.4),
        transform: `translateY(${(1 - show) * 30}px)`,
        zIndex: 10,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 18, fontWeight: 700, color: '#1d2430' }}>
        <Sparkles size={20} color="#7c3aed" strokeWidth={2.2} /> Bilan écrit
      </div>
      <div style={{ marginTop: 18, ...label('#6b7480') }}>TES MOTS</div>
      <div style={{ marginTop: 6, fontSize: 20, lineHeight: 1.45, color: '#4b5563' }}>« {REPLY} »</div>
      <div style={{ marginTop: 20, ...label('#7c3aed') }}>FORMULATION PROPOSÉE</div>
      <div style={{ marginTop: 8, paddingLeft: 16, borderLeft: '4px solid #a78bfa', fontSize: 26, lineHeight: 1.42, color: '#1d2430' }}>
        {typed(SUGGESTED, s, COACH + 10, COACH + 130)}
      </div>
      <div
        style={{ marginTop: 22, padding: '14px 16px', borderRadius: 12, background: 'rgba(0,97,155,0.08)', display: 'flex', alignItems: 'center', gap: 10, fontSize: 18, color: '#1d2430', opacity: clamp(goal * 1.4) }}
      >
        <Target size={20} color="#00619b" strokeWidth={2.2} />
        <b>Prochain objectif d’entraînement :</b> poser ta limite en une phrase.
      </div>
      <div style={{ position: 'absolute', left: 26, bottom: 22, display: 'flex', gap: 10, opacity: clamp(next * 1.4), transform: `translateY(${(1 - next) * 12}px)` }}>
        <Button style={{ fontSize: 16, padding: '9px 16px' }}>Conserver une sélection</Button>
        <Button kind="outline" style={{ fontSize: 16, padding: '9px 16px' }}>
          Préparer un exercice sur cet objectif
        </Button>
      </div>
    </div>
  );
}

export function Theatre() {
  const s = useCurrentFrame() - LEAD;
  const pointer =
    s >= SEND - 70 && s < REVIEW + 50
      ? pointerAt(s, { x: 1260, y: 1120 }, [
          { at: SEND, to: toScreen(761, 236 + 470 - 14 - 24) },
          { at: REVIEW, to: toScreen(964, 236 + 470 - 14 - 24) },
        ])
      : null;
  return (
    <Stage
      s={s}
      length={SLOTS.theatre.length}
      icon={Drama}
      name="Théâtre"
      title={COPY.spaces.theatre}
      picture={{ file: 'spaces-theatre.jpg', focus: '76% 30%' }}
      clicks={[SEND, REVIEW]}
      pointer={pointer}
    >
      <SpaceWindow active="growth">
        <PageHead icon={Drama} title="Théâtre" intro="Répète une conversation difficile, puis travaille les mots que tu souhaites employer." />
        <Steps steps={['Préparer', 'Répéter', 'Faire le point']} current={1} top={112} s={s} advanceAt={REVIEW} />
        <div style={{ position: 'absolute', left: 16, top: 184, display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontSize: 20, fontWeight: 700, color: '#1d2430', marginRight: 6 }}>Protéger mon vendredi</span>
          <Chip label="Situation" value="Poser une limite" />
          <Chip label="Résistance" value="Équilibrée" />
        </div>
        <Dialogue s={s} />
        <Coach s={s} />
      </SpaceWindow>
    </Stage>
  );
}
