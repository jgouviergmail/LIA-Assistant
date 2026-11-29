/**
 * Section « inbox » (beats 112-143, 56-72 s, one more pass of the groove ending on the riser):
 * « Ta boîte, déjà triée. » « L’urgent d’abord. » « Tu corriges, elle retient. »
 *
 * The inbox analysis of Tools › Mail (ADR-399), drawn after the product's screen with its
 * French labels (`workbench.mail.analysis.*`): new mails land « en cours d'analyse », LIA
 * classes each one once — Urgent, Action attendue, Important, Information, Facturation,
 * Inutile — with what to remember, the counters fill, « À voir d'abord » names the mail that
 * matters. One click on « Répondre » opens the reply LIA prepared, which waits for the
 * person's own send. A promotion LIA filed as information is put back in its place with
 * « Toujours pour Shopmania »: the correction is the person's, and it holds for the sender.
 * Every name, mail and figure is fictitious.
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { CalendarPlus, Check, Mail, Reply, Sparkles } from 'lucide-react';
import { COPY } from '../copy';
import { BOUNCY, SNAPPY, SOFT, clamp, easeIn, easeInOut, easeOut, lerp, pop, ramp, typed } from '../motion';
import { AppWindow, Cursor, Toggle } from '../parts/Ui';
import { KineticBlock } from '../parts/Type';
import { Companion, type CompanionCue } from '../parts/Companion';

const LEAD = 20;
const W = 1120;
const H = 860;
/** Frames (from the scene's origin) of the person's gestures, on the beat grid. */
const REPLY = 450;
const CHIP = 690;
const CHOOSE = 750;
const REMEMBER = 790;
const SAVE = 840;

type Category = 'urgent' | 'action' | 'important' | 'information' | 'billing' | 'noise';

const CATEGORY: Record<Category, { label: string; ink: string; tint: string }> = {
  urgent: { label: 'Urgent', ink: '#b91c1c', tint: 'rgba(220,38,38,0.12)' },
  action: { label: 'Action attendue', ink: '#c2410c', tint: 'rgba(234,88,12,0.12)' },
  important: { label: 'Important', ink: '#b45309', tint: 'rgba(217,119,6,0.13)' },
  information: { label: 'Information', ink: '#1d4ed8', tint: 'rgba(37,99,235,0.11)' },
  billing: { label: 'Facturation', ink: '#6d28d9', tint: 'rgba(124,58,237,0.11)' },
  noise: { label: 'Inutile', ink: '#4b5563', tint: 'rgba(75,85,99,0.12)' },
};

type Row = { sender: string; at: string; category: Category; summary: string; action?: 'reply' | 'event' };

const ROWS: Row[] = [
  { sender: 'Studio Nord', at: '07:10', category: 'urgent', summary: 'Livraison décalée au 22 octobre ; le créneau tient jusqu’à 17 h.', action: 'reply' },
  { sender: 'Morgan', at: '09:10', category: 'action', summary: 'Trois décisions pour lundi : la date, le budget, l’accessibilité.', action: 'reply' },
  { sender: 'Cabinet Lemaire', at: '08:40', category: 'action', summary: 'Ton contrôle passe au mercredi 14 à 8 h 30.', action: 'event' },
  { sender: 'Sam', at: '08:10', category: 'important', summary: 'Le prototype annoté est prêt pour la revue de 10 h.' },
  { sender: 'Galerie de la Ville', at: 'hier', category: 'information', summary: 'Ta place est réservée samedi, atelier photo à 10 h.' },
  { sender: 'Northland Energy', at: 'hier', category: 'billing', summary: 'Facture d’octobre : 84,20 €, prélevée le 18.' },
  { sender: 'Streamly', at: 'hier', category: 'billing', summary: 'Abonnement renouvelé : 12,99 € ce mois-ci.' },
  { sender: 'Shopmania', at: 'hier', category: 'information', summary: '−40 % sur tout ce week-end.' },
];
/** The last row is the promotion the person reclassifies. */
const PROMO = ROWS.length - 1;

/** When each row lands, then when LIA has classed it (frames from the origin). */
const arrive = (i: number) => 18 + i * 9;
const classed = (i: number) => 132 + i * 18;

const COUNTS: Array<{ category: Category; one: string; other: string }> = [
  { category: 'urgent', one: 'urgent', other: 'urgents' },
  { category: 'action', one: 'action', other: 'actions' },
  { category: 'important', one: 'important', other: 'importants' },
  { category: 'information', one: 'info', other: 'infos' },
  { category: 'billing', one: 'facture', other: 'factures' },
  { category: 'noise', one: 'inutile', other: 'inutiles' },
];

const FIRST = 'Studio Nord décale la livraison';
const DRAFT =
  'Bonjour, merci pour la mise à jour. Le 22 octobre nous convient si un premier lot part le 19 : pouvez-vous le confirmer avant 17 h ?';

/** Row geometry inside the window's content (below the 84-px bar). */
const TABLE_TOP = 196;
const ROW_H = 66;
const COL = { category: 22, received: 222, sender: 312, summary: 520, actions: 944 };

function categoryOf(i: number, s: number): Category {
  return i === PROMO && s >= SAVE + 6 ? 'noise' : ROWS[i].category;
}

function Spinner({ s }: { s: number }) {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" style={{ transform: `rotate(${s * 12}deg)` }}>
      <circle cx="9" cy="9" r="7" fill="none" stroke="rgba(107,116,128,0.3)" strokeWidth="2.5" />
      <path d="M9 2 A7 7 0 0 1 16 9" fill="none" stroke="#6b7480" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

function Chip({ category, scale = 1, style }: { category: Category; scale?: number; style?: React.CSSProperties }) {
  const c = CATEGORY[category];
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 7,
        padding: '6px 12px',
        borderRadius: 10,
        fontSize: 17,
        fontWeight: 650,
        color: c.ink,
        background: c.tint,
        border: `1px solid ${c.tint.replace(/0\.1\d\)$/, '0.32)')}`,
        transform: `scale(${scale})`,
        transformOrigin: 'left center',
        whiteSpace: 'nowrap',
        ...style,
      }}
    >
      <i style={{ width: 8, height: 8, borderRadius: 4, background: c.ink }} />
      {c.label}
    </span>
  );
}

function Tabs() {
  const tabs = ['Agenda', 'Tâches', 'Contacts', 'Fichiers', 'Lumières'];
  return (
    <div style={{ position: 'absolute', left: 20, top: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
      <span style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '9px 16px', borderRadius: 12, background: 'rgba(0,97,155,0.12)', border: '1px solid rgba(0,97,155,0.3)', color: '#00619b', fontSize: 19, fontWeight: 650 }}>
        <Mail size={20} strokeWidth={2.2} />
        Messagerie
        <span style={{ fontSize: 14, fontWeight: 600, color: '#6b7480' }}>Google</span>
        <span style={{ fontSize: 14, fontWeight: 700, color: '#fff', background: '#00619b', borderRadius: 999, padding: '1px 8px' }}>8</span>
      </span>
      {tabs.map((tab) => (
        <span key={tab} style={{ padding: '9px 14px', borderRadius: 12, border: '1px solid #e1ddd5', background: 'rgba(255,255,255,0.45)', color: '#2f3741', fontSize: 18 }}>
          {tab}
        </span>
      ))}
    </div>
  );
}

function AnalysisBar({ s }: { s: number }) {
  const firstText = typed(FIRST, s, 300, 360);
  return (
    <div
      className="card"
      style={{ position: 'absolute', left: 16, right: 16, top: 72, height: 64, borderRadius: 16, display: 'flex', alignItems: 'center', gap: 10, padding: '0 16px', background: '#faf9f6' }}
    >
      <Sparkles size={22} color="#7c3aed" strokeWidth={2.2} />
      <b style={{ fontSize: 19, color: '#2f3741', marginRight: 4 }}>LIA</b>
      {COUNTS.map(({ category, one, other }) => {
        const n = ROWS.reduce((total, _, i) => total + (s >= classed(i) && categoryOf(i, s) === category ? 1 : 0), 0);
        if (n === 0) return null;
        const c = CATEGORY[category];
        const last = Math.max(...ROWS.map((_, i) => (categoryOf(i, s) === category ? classed(i) : -1)));
        const bump = 1 + 0.18 * (1 - ramp(s, Math.max(last, category === 'noise' ? SAVE + 6 : last), 14));
        return (
          <span
            key={category}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 11px', borderRadius: 9, fontSize: 16, fontWeight: 650, color: c.ink, background: c.tint, transform: `scale(${bump})`, whiteSpace: 'nowrap' }}
          >
            {n} {n === 1 ? one : other}
          </span>
        );
      })}
      {s < classed(ROWS.length - 1) + 10 && (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 16, color: '#6b7480' }}>
          <Spinner s={s} /> Analyse en cours…
        </span>
      )}
      {s >= 300 && (
        <span style={{ marginLeft: 8, fontSize: 17, color: '#2f3741', whiteSpace: 'nowrap', overflow: 'hidden' }}>
          <b>À voir d’abord :</b> {firstText}
        </span>
      )}
    </div>
  );
}

function TableHead() {
  const head = (label: string, left: number) => (
    <span style={{ position: 'absolute', left, top: 0, fontSize: 14, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: '#6b7480' }}>{label}</span>
  );
  return (
    <div style={{ position: 'absolute', left: 16, right: 16, top: TABLE_TOP - 38, height: 30 }}>
      {head('Catégorie', COL.category)}
      {head('Reçu', COL.received)}
      {head('Expéditeur', COL.sender)}
      {head('Ce qu’il faut retenir', COL.summary)}
      {head('Actions', COL.actions)}
    </div>
  );
}

function RowView({ row, i, s }: { row: Row; i: number; s: number }) {
  const land = pop(s, arrive(i), SOFT);
  const done = s >= classed(i);
  const chipIn = pop(s, classed(i), BOUNCY);
  const text = ramp(s, classed(i) + 4, 16, easeOut);
  const category = categoryOf(i, s);
  const swap = i === PROMO ? ramp(s, SAVE + 6, 16, easeOut) : 1;
  const top = TABLE_TOP + i * ROW_H;
  const hover = i === 0 && s >= REPLY - 40 && s < REPLY + 200 ? 1 : 0;
  return (
    <div
      style={{
        position: 'absolute',
        left: 16,
        right: 16,
        top,
        height: ROW_H - 6,
        borderRadius: 14,
        background: hover ? 'rgba(0,97,155,0.06)' : i % 2 ? 'rgba(255,255,255,0.35)' : 'rgba(255,255,255,0.6)',
        border: '1px solid rgba(225,221,213,0.9)',
        opacity: clamp(land * 1.5),
        transform: `translateY(${(1 - land) * 26}px)`,
      }}
    >
      <div style={{ position: 'absolute', left: COL.category, top: 14 }}>
        {done ? (
          <Chip category={category} scale={(0.7 + 0.3 * chipIn) * (i === PROMO && s >= SAVE + 6 ? 0.9 + 0.1 * swap : 1)} />
        ) : (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, padding: '6px 12px', borderRadius: 10, fontSize: 16, color: '#6b7480', background: 'rgba(107,116,128,0.1)' }}>
            <Spinner s={s} /> En cours d’analyse
          </span>
        )}
      </div>
      <span style={{ position: 'absolute', left: COL.received, top: 18, fontSize: 18, color: '#6b7480', fontVariantNumeric: 'tabular-nums' }}>{row.at}</span>
      <span style={{ position: 'absolute', left: COL.sender, top: 17, fontSize: 19, fontWeight: 650, color: '#2f3741', whiteSpace: 'nowrap' }}>{row.sender}</span>
      <div style={{ position: 'absolute', left: COL.summary, top: 17, width: 404, height: 28 }}>
        {text < 1 && (
          <div style={{ position: 'absolute', left: 0, top: 6, width: 360, height: 14, borderRadius: 7, background: 'linear-gradient(90deg, rgba(107,116,128,0.14), rgba(107,116,128,0.06))', opacity: 1 - text }} />
        )}
        <span style={{ position: 'absolute', left: 0, top: 0, fontSize: 18, color: '#2f3741', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 404, opacity: text }}>{row.summary}</span>
      </div>
      {row.action && (
        <span
          style={{
            position: 'absolute',
            left: COL.actions,
            top: 11,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 7,
            padding: '7px 12px',
            borderRadius: 10,
            fontSize: 16,
            fontWeight: 650,
            color: '#00619b',
            border: '1.5px solid rgba(0,97,155,0.42)',
            background: i === 0 && s >= REPLY && s < REPLY + 10 ? 'rgba(0,97,155,0.18)' : 'rgba(255,255,255,0.7)',
            opacity: text,
            transform: `scale(${i === 0 && s >= REPLY && s < REPLY + 8 ? 0.94 : 1})`,
          }}
        >
          {row.action === 'reply' ? <Reply size={17} strokeWidth={2.3} /> : <CalendarPlus size={17} strokeWidth={2.3} />}
          {row.action === 'reply' ? 'Répondre' : 'Agenda'}
        </span>
      )}
    </div>
  );
}

/** The reply LIA prepared, opened by the click: it waits for the person's own send. */
function DraftCard({ s }: { s: number }) {
  const open = pop(s, REPLY + 6, SNAPPY);
  const close = ramp(s, CHIP - 40, 24, easeIn);
  if (s < REPLY + 4 || close >= 1) return null;
  return (
    <div
      className="card"
      style={{
        position: 'absolute',
        left: 480,
        top: TABLE_TOP + ROW_H - 2,
        width: 600,
        padding: '18px 22px 18px',
        background: '#fbfaf8',
        boxShadow: '0 24px 60px rgba(20,30,50,0.22), 0 2px 6px rgba(20,30,50,0.08)',
        opacity: clamp(open * 1.4) * (1 - close),
        transform: `translateY(${(1 - open) * -16}px) scale(${0.96 + 0.04 * open})`,
        transformOrigin: '50% 0',
        zIndex: 20,
      }}
    >
      <div style={{ fontSize: 14, fontWeight: 750, letterSpacing: '0.12em', color: '#00619b' }}>BROUILLON · À STUDIO NORD</div>
      <p style={{ marginTop: 10, fontSize: 19, lineHeight: 1.45, color: '#1d2430' }}>{typed(DRAFT, s, REPLY + 14, REPLY + 96)}</p>
      <div style={{ marginTop: 12, display: 'flex', alignItems: 'center', gap: 10, fontSize: 16, color: '#6b7480' }}>
        <Check size={18} color="#059669" strokeWidth={2.6} /> Rien n’est envoyé sans ton clic.
      </div>
      <div style={{ marginTop: 14, display: 'flex', gap: 10 }}>
        <span className="btn btn-primary" style={{ fontSize: 18, padding: '10px 20px' }}>Envoyer</span>
        <span className="btn btn-outline" style={{ fontSize: 18, padding: '10px 20px' }}>Modifier</span>
      </div>
    </div>
  );
}

/** « Classer cet e-mail »: the person's correction, kept for every mail of the sender. */
function ClassDialog({ s }: { s: number }) {
  const open = pop(s, CHIP + 8, SNAPPY);
  const close = ramp(s, SAVE + 4, 14, easeIn);
  if (s < CHIP + 6 || close >= 1) return null;
  const chosen = s >= CHOOSE;
  const remember = ramp(s, REMEMBER, 10, easeOut);
  const choices: Category[] = ['urgent', 'action', 'important', 'information', 'billing', 'noise'];
  return (
    <>
      <div style={{ position: 'absolute', inset: 0, background: `rgba(20,24,34,${0.32 * clamp(open) * (1 - close)})`, zIndex: 30 }} />
      <div
        className="card"
        style={{
          position: 'absolute',
          left: W / 2 - 300,
          top: 150,
          width: 600,
          padding: '24px 26px 22px',
          background: '#fbfaf8',
          zIndex: 31,
          opacity: clamp(open * 1.4) * (1 - close),
          transform: `scale(${0.94 + 0.06 * open})`,
        }}
      >
        <div style={{ fontSize: 24, fontWeight: 700, color: '#1d2430' }}>Classer cet e-mail</div>
        <div style={{ marginTop: 6, fontSize: 17, color: '#6b7480' }}>De Shopmania : « −40 % sur tout ce week-end »</div>
        <div style={{ marginTop: 18, fontSize: 15, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: '#6b7480' }}>Sa catégorie</div>
        <div style={{ marginTop: 10, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
          {choices.map((category) => {
            const selected = category === (chosen ? 'noise' : 'information');
            const c = CATEGORY[category];
            const press = category === 'noise' && s >= CHOOSE && s < CHOOSE + 8 ? 0.96 : 1;
            return (
              <div
                key={category}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '12px 14px',
                  borderRadius: 12,
                  fontSize: 18,
                  fontWeight: selected ? 700 : 550,
                  color: '#2f3741',
                  border: selected ? `2px solid ${c.ink}` : '1px solid #e1ddd5',
                  background: selected ? c.tint : 'rgba(255,255,255,0.6)',
                  transform: `scale(${press})`,
                }}
              >
                <i style={{ width: 10, height: 10, borderRadius: 5, background: c.ink }} />
                {c.label}
              </div>
            );
          })}
        </div>
        <div style={{ marginTop: 18, display: 'flex', alignItems: 'center', gap: 14, fontSize: 19, color: '#2f3741' }}>
          <div style={{ transform: 'scale(0.82)', transformOrigin: 'left center' }}>
            <Toggle on={remember} />
          </div>
          <span style={{ marginLeft: -10 }}>Toujours pour Shopmania</span>
        </div>
        <div style={{ marginTop: 20, display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <span className="btn btn-outline" style={{ fontSize: 18, padding: '10px 20px' }}>Annuler</span>
          <span className="btn btn-primary" style={{ fontSize: 18, padding: '10px 22px', transform: `scale(${s >= SAVE && s < SAVE + 8 ? 0.95 : 1})` }}>Classer</span>
        </div>
      </div>
    </>
  );
}

function Toast({ s }: { s: number }) {
  const show = pop(s, SAVE + 12, SOFT) * (1 - ramp(s, SAVE + 110, 20, easeIn));
  if (s < SAVE + 10) return null;
  return (
    <div
      style={{
        position: 'absolute',
        left: W / 2 - 280,
        bottom: 26,
        width: 560,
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
      Les e-mails de Shopmania sont classés en Inutile.
    </div>
  );
}

function Mailbox({ s }: { s: number }) {
  return (
    <AppWindow width={W} height={H} active="tools">
      <Tabs />
      <AnalysisBar s={s} />
      <TableHead />
      {ROWS.map((row, i) => (
        <RowView key={row.sender} row={row} i={i} s={s} />
      ))}
      <DraftCard s={s} />
      <ClassDialog s={s} />
      <Toast s={s} />
    </AppWindow>
  );
}

type Pose = { cx: number; cy: number; s: number; ry: number; rx: number; o: number };
const P_IN: Pose = { cx: 1600, cy: 590, s: 0.92, ry: -32, rx: 6, o: 0 };
const P_MAIN: Pose = { cx: 1300, cy: 540, s: 1, ry: -5, rx: 1.5, o: 1 };
const P_CLOSE: Pose = { cx: 1290, cy: 520, s: 1.04, ry: 0, rx: 0, o: 1 };
const P_OUT: Pose = { cx: 1440, cy: 600, s: 0.86, ry: -24, rx: 6, o: 0 };
const mix = (a: Pose, b: Pose, t: number): Pose => ({
  cx: lerp(a.cx, b.cx, t),
  cy: lerp(a.cy, b.cy, t),
  s: lerp(a.s, b.s, t),
  ry: lerp(a.ry, b.ry, t),
  rx: lerp(a.rx, b.rx, t),
  o: lerp(a.o, b.o, t),
});
/** A point of the window's content (below its bar) on the screen, at a pose without rotation. */
const toScreen = (x: number, y: number, p: Pose) => ({ x: p.cx + p.s * (x - W / 2), y: p.cy + p.s * (y + 84 - H / 2) });

/** BIP watches the sorting land (a nod per class), is pleased with the reply, perks at the rule. */
const INBOX_CUES: CompanionCue[] = [
  { at: 0, expression: 'attentive' },
  { at: 0, gaze: { x: -0.7, y: -0.2 } },
  ...ROWS.map((_, i) => ({ at: classed(i) - 60, nod: 0.45 }) as CompanionCue),
  { at: REPLY + 20 - 60, expression: 'joy' },
  { at: REPLY + 20 - 60, gaze: { x: -0.5, y: 0.1 } },
  { at: SAVE + 10 - 60, gesture: 'perk' },
  { at: SAVE + 10 - 60, gaze: { x: 0, y: 0 } },
];

export function Inbox() {
  const lf = useCurrentFrame();
  const s = lf - LEAD;

  let pose = mix(P_IN, P_MAIN, ramp(s, -20, 44, easeOut));
  pose = mix(pose, P_CLOSE, ramp(s, CHIP - 30, 40, easeInOut));
  pose = mix(pose, P_OUT, ramp(s, 920, 40, easeIn));

  // The person's pointer: to « Répondre » on the first row, then to the promotion's chip, the
  // « Inutile » choice, the switch and « Classer ».
  const replyAt = toScreen(16 + COL.actions + 58, TABLE_TOP + 30, P_MAIN);
  const chipAt = toScreen(16 + COL.category + 70, TABLE_TOP + PROMO * ROW_H + 30, P_CLOSE);
  const noiseAt = toScreen(W / 2 + 150, 150 + 24 + 6 + 18 + 10 + 2 * 54 + 22 + 40, P_CLOSE);
  const rememberAt = toScreen(W / 2 - 300 + 26 + 30, 150 + 24 + 6 + 18 + 10 + 3 * 54 + 18 + 56, P_CLOSE);
  const saveAt = toScreen(W / 2 + 300 - 26 - 50, 150 + 24 + 6 + 18 + 10 + 3 * 54 + 18 + 56 + 66, P_CLOSE);
  const path = (a: { x: number; y: number }, b: { x: number; y: number }, t: number) => ({
    x: lerp(a.x, b.x, t),
    y: lerp(a.y, b.y, t) + Math.sin(t * Math.PI) * 18,
  });
  const start = { x: 1180, y: 1100 };
  let cursor = path(start, replyAt, ramp(s, REPLY - 64, 60, easeInOut));
  cursor = s >= REPLY + 40 ? path(replyAt, chipAt, ramp(s, CHIP - 64, 60, easeInOut)) : cursor;
  cursor = s >= CHIP + 10 ? path(chipAt, noiseAt, ramp(s, CHOOSE - 40, 36, easeInOut)) : cursor;
  cursor = s >= CHOOSE + 8 ? path(noiseAt, rememberAt, ramp(s, REMEMBER - 30, 26, easeInOut)) : cursor;
  cursor = s >= REMEMBER + 8 ? path(rememberAt, saveAt, ramp(s, SAVE - 36, 32, easeInOut)) : cursor;
  const clicks = [REPLY, CHIP, CHOOSE, REMEMBER, SAVE];
  const pressed = clicks.some((c) => s >= c && s < c + 8);
  const lastClick = Math.max(...clicks.filter((c) => s >= c));
  const ripple = Number.isFinite(lastClick) ? clamp((s - lastClick) / 22) : 0;
  const cursorShown = s >= REPLY - 70 && s < SAVE + 50;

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
          <Mailbox s={s} />
        </div>
      </div>

      {s >= 60 && s < 940 && (
        <div
          style={{
            position: 'absolute',
            left: 1640,
            top: 760,
            opacity: ramp(s, 60, 16) * (1 - ramp(s, 900, 30)),
            transform: `translateY(${(1 - pop(s, 60, BOUNCY)) * 220 + Math.sin(s / 26) * 5}px)`,
            zIndex: 50,
          }}
        >
          <Companion id="inbox-bip" frame={s - 60} size={250} cues={INBOX_CUES} />
        </div>
      )}

      <KineticBlock frame={s} start={10} end={400} lines={COPY.inbox.sorted} x={96} y={330} size={96} slam />
      <KineticBlock frame={s} start={410} end={650} lines={COPY.inbox.first} x={96} y={330} size={96} slam />
      <KineticBlock frame={s} start={662} end={944} lines={COPY.inbox.learns} x={96} y={330} size={96} slam />

      {cursorShown && (
        <div style={{ opacity: 1 - ramp(s, SAVE + 26, 18) }}>
          <Cursor x={cursor.x} y={cursor.y} press={pressed ? 1 : 0} ripple={ripple} />
        </div>
      )}
    </div>
  );
}
