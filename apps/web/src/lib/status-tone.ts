/**
 * Which badge tone a status deserves — decided once, for the whole app.
 *
 * Three components used to carry their own `Record<string, string>` of Tailwind
 * classes for the same job. Hand-written classes bypass the design-system
 * contrast guard (which covers `Badge`'s variants across five themes × light
 * and dark), and they drifted: `high` and `medium` both rendered as a
 * 10 %-opacity tint of two tokens only 23° apart in OKLCH hue
 * (`--color-destructive` at 27°, `--color-warning` at 50°). Measured on real
 * data — 89 `high` rows and 113 `medium` rows that the reader could not tell
 * apart.
 *
 * So these functions name a TONE and `Badge` renders it. **Density, not hue
 * alone, carries the hierarchy**: `alert` is a SOLID fill, `warning` a tint,
 * `secondary` neutral — a distinction that survives two hues the eye reads as
 * one, and one that still works in monochrome. The first attempt used
 * `destructive`, whose badge ground is itself a pale tint, and the two levels
 * still looked alike on a real screen.
 *
 * Every unknown value returns the NEUTRAL tone. A status the backend adds
 * later must not arrive shouting: rendering an unrecognised level in red would
 * be a claim about urgency nobody made.
 */

import type { SettledReplyStatus } from '@/lib/mail-reply-state';
import type { ResidentState, SessionEnd } from '@/types/residents';

/** The `Badge` variants this module is allowed to return. */
export type BadgeTone =
  'default' | 'alert' | 'secondary' | 'success' | 'destructive' | 'warning' | 'info' | 'outline';

const NEUTRAL: BadgeTone = 'secondary';

/** Accepted content labels, independent from provider read/important flags. */
export function classificationTone(value: string): BadgeTone {
  if (value === 'phishing_scam' || value === 'critical') return 'alert';
  // A live trait with no semantic family takes the theme colour, never the inactive grey.
  if (value === 'reply_expected') return 'default';
  return value === 'urgent' ? 'warning' : NEUTRAL;
}

/**
 * Where a mail stands in its conversation (ADR-379) — only what stays true is shown.
 * An answer given settles the mail; a reply received just happened.
 */
export function replyStateTone(status: SettledReplyStatus): BadgeTone {
  return status === 'answered' ? 'success' : 'info';
}

/** Priority as the card's leading edge — a ramp, not a binary. */
const PRIORITY_ACCENT: Record<string, string> = {
  urgent: 'border-l-destructive',
  high: 'border-l-warning',
  medium: 'border-l-primary/40',
  low: 'border-l-border',
};

/**
 * Priority level: `low` | `medium` | `high`, plus the workboard's `urgent`.
 *
 * `urgent` shares `alert` with `high` rather than displacing it (ADR-276). The
 * measurement below forbids demoting `high` to a pale tint, and `alert` is the
 * ONLY solid ground the badge offers — so the two top levels share the
 * ATTENTION family and are told apart by their WORD, which the badge carries
 * anyway. Rendering `urgent` on the fallback instead would have painted the
 * most urgent ticket of the board in the grey the owner rule reserves for
 * inactive elements.
 */
const PRIORITY: Record<string, BadgeTone> = {
  urgent: 'alert',
  // SOLID, not the pale `destructive`: measured on screen, a red-100 ground and
  // a warning/10 ground are the same level to the eye.
  high: 'alert',
  medium: 'warning',
  low: NEUTRAL,
};

/** Provenance outcome: what a signal did to a belief. */
const OUTCOME: Record<string, BadgeTone> = {
  origin: 'info',
  evidence: 'success',
  contradiction: 'warning',
};

/** Which way an exchanged message or email travelled. */
const DIRECTION: Record<string, BadgeTone> = {
  sent: 'info',
  received: 'success',
};

/**
 * The lifecycle vocabulary, shared by every domain that reports a state.
 *
 * `error`, `completed`, `active`, `syncing` and `pending` mean the same thing
 * wherever the backend emits them, so they get their tone from ONE table. Each
 * screen deciding for itself is exactly how the same meaning ended up wearing
 * three colours: "running fine" was blue on MCP servers and scheduled actions,
 * green on Drive sources and documents, and plain GREY on recent calls — where
 * `failed` and `completed` were, as a result, the same pill.
 *
 * Five semantic families, and no more:
 *
 *  - `success`     — it worked, or it is working
 *  - `info`        — it is happening right now
 *  - `destructive` — it failed
 *  - `warning`     — it needs attention, but nothing is broken
 *  - `secondary`   — inert: nothing happened, and nothing is wrong
 *
 * `alert` (the solid fill) is deliberately absent: ADR-205 reserves it for the
 * PRIORITY hierarchy, where two pale tints could not be told apart. A lifecycle
 * status is a fact, not an alarm.
 */
const LIFECYCLE: Record<string, BadgeTone> = {
  // The workboard's columns (ADR-276). Four of them were unknown to this
  // table and fell to the neutral fallback, so three LIVE states — « à faire »,
  // « en attente », « en validation » — wore the badge the owner rule reserves
  // for inactive elements. Declared here rather than left to the fallback:
  // `idea` IS inert, and that must read as a decision. The `cancelled` entry
  // further down belongs to telephony and the exports — never a board column,
  // which is why dropping « Annulé » from the board leaves it standing.
  idea: NEUTRAL,
  // Live work with no semantic family of its own: the theme colour, per the
  // owner rule on active traits.
  todo: 'default',
  // It waits for the person; nothing is broken.
  waiting: 'warning',
  // LIA prepared an action and needs the person's go: the same wait, sharper.
  confirming: 'warning',
  // A run produced a result nobody has read yet — it just happened.
  validating: 'info',
  // Succeeded, or running normally.
  active: 'success',
  completed: 'success',
  connected: 'success',
  succeeded: 'success',
  ready: 'success',
  done: 'success',
  // A Fish Audio voice the vendor trained (ADR-345): it speaks.
  trained: 'success',
  // In flight.
  dialing: 'info',
  in_progress: 'info',
  executing: 'info',
  syncing: 'info',
  processing: 'info',
  reindexing: 'info',
  pending: 'info',
  queued: 'info',
  running: 'info',
  claimed: 'info',
  // A Fish Audio voice the vendor is still preparing (ADR-345).
  created: 'info',
  training: 'info',
  // Failed.
  error: 'destructive',
  failed: 'destructive',
  // The effect register's own three (ADR-263). They lived in a per-screen
  // map inside `EffectsJournal` — the very thing this module exists to end —
  // where « succeeded » rendered as the theme colour rather than as success,
  // and « in progress » as grey rather than as in-flight.
  // `refused` is NEUTRAL on the habits precedent: a refusal is a decision,
  // not an incident. `abandoned` (« Interrupted ») is the one that needs
  // attention without anything being broken — the record is incomplete.
  // Needs attention, but not broken.
  auth_required: 'warning',
  partial: 'warning',
  degraded: 'warning',
  abandoned: 'warning',
  // Inert. A call nobody answered is not an incident, and an export past its
  // shelf life is not one either — grey is the tone of the INACTIVE.
  inactive: NEUTRAL,
  disabled: NEUTRAL,
  idle: NEUTRAL,
  cancelled: NEUTRAL,
  no_answer: NEUTRAL,
  voicemail: NEUTRAL,
  expired: NEUTRAL,
  refused: NEUTRAL,
  // Habits (ADR-214): a paused habit is dormant and a blocked one is the
  // user's never-relearn tombstone — both INACTIVE by the owner rule, told
  // apart by their label, never by an alarm colour (a refusal is not an
  // incident).
  paused: NEUTRAL,
  blocked: NEUTRAL,
  // A proactive discussion (ADR-358): the person answered it, or set it aside
  // (a decision, never an incident). « pending » and « expired » are above.
  engaged: 'success',
  dismissed: NEUTRAL,
  // An operations run (ADR-408): recorded and not yet confirmed by its host is
  // in flight like « running »; « lost » has no result nobody will ever read —
  // the record is incomplete, nothing is broken (the « abandoned » precedent).
  starting: 'info',
  lost: 'warning',
};

/**
 * How one command of an operations run ended (ADR-408). A refused command is a
 * decision of the host's rules — nothing is broken, and the person may have to
 * decide: it needs them, like « unknown », a run cut before it could say. One
 * that never started is inert, the only grey of the family.
 */
const COMMAND_OUTCOME: Record<string, BadgeTone> = {
  ran: 'success',
  failed: 'destructive',
  refused: 'warning',
  never: NEUTRAL,
  unknown: 'warning',
};

/**
 * Tone for the end of one command of an operations run.
 *
 * Args:
 *   outcome: `ran`, `failed`, `refused`, `never` or `unknown`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function commandOutcomeTone(outcome: string): BadgeTone {
  return COMMAND_OUTCOME[outcome] ?? NEUTRAL;
}

/**
 * How an owner call's words reached the chat (phone as a channel). The turn
 * ran: green; it ran and left drafts to confirm: warning; the person was NOT
 * the one on the line, nobody picked up, or nothing was said: neutral — a
 * normal end of a call; a refusal, a line that failed or a failure:
 * destructive, because a notification stood in for an answer and the person
 * should know why.
 */
const RELAY_OUTCOME: Record<string, BadgeTone> = {
  answered: 'success',
  waiting: 'warning',
  empty: NEUTRAL,
  not_owner: NEUTRAL,
  unanswered: NEUTRAL,
  call_failed: 'destructive',
  pending_question: 'warning',
  busy: 'warning',
  quota_blocked: 'destructive',
  failed: 'destructive',
};

/** What a finished call achieved. */
const CALL_OUTCOME: Record<string, BadgeTone> = {
  objective_met: 'success',
  partial: 'warning',
  // A callee who declines, or a line nobody picks up, is a normal outcome of a
  // phone call. Red would report a malfunction where none occurred.
  declined: NEUTRAL,
  unreachable: NEUTRAL,
};

/**
 * Priority as a card ACCENT: the coloured edge a board is read by.
 *
 * Deliberately a four-level RAMP where `priorityTone` has three: the badge
 * marks the exception (`high` and `urgent` are both simply « loud », which is
 * why they share `alert`), while the edge RANKS — an edge that painted high
 * and urgent the same would carry no information at all. Read together on one
 * card they agree: the badge says « above the default », the edge says how far.
 *
 * Args:
 *   priority: `low`, `medium`, `high` or `urgent`.
 *
 * Returns:
 *   The border class for the card's leading edge; the neutral border for
 *   anything this build does not know.
 */
export function priorityAccent(priority: string): string {
  return PRIORITY_ACCENT[priority] ?? 'border-l-border';
}

/**
 * The INK of a priority's mark — the edge's own tone, one entry per edge
 * entry above, so a list item and the card it ranks can never disagree
 * (ADR-276, D81). `medium` takes the accent at full strength: a dimmed ink
 * is refused by the text guard, and a 3.5 px glyph carries no wash.
 */
const PRIORITY_INK: Record<string, string> = {
  urgent: 'text-destructive',
  high: 'text-warning',
  medium: 'text-primary',
  low: 'text-muted-foreground',
};

export function priorityInk(priority: string): string {
  return PRIORITY_INK[priority] ?? 'text-muted-foreground';
}

/**
 * The GROUND a card sits on, for the one priority that must be seen across a
 * whole board rather than read on one card.
 *
 * `urgent` and `high` share the same badge tone (both are alert red: measured,
 * a red-100 ground and a warning/10 ground are the same level to the eye), so
 * the edge alone was the only thing telling them apart — four pixels. A pastel
 * ground separates them at a glance without shouting: everything else keeps the
 * card's normal surface.
 */
export function priorityGround(priority: string): string {
  return priority === 'urgent' ? 'bg-destructive/10' : '';
}

/**
 * Tone for a notification priority.
 *
 * Args:
 *   priority: The raw value, as the backend published it.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function priorityTone(priority: string): BadgeTone {
  return PRIORITY[priority] ?? NEUTRAL;
}

/**
 * Tone for a provenance outcome.
 *
 * Args:
 *   outcome: `origin`, `evidence` or `contradiction`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function outcomeTone(outcome: string): BadgeTone {
  return OUTCOME[outcome] ?? NEUTRAL;
}

/**
 * Tone for the direction of an exchange.
 *
 * Args:
 *   direction: `sent` or `received`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function directionTone(direction: string): BadgeTone {
  return DIRECTION[direction] ?? NEUTRAL;
}

/**
 * Tone for a lifecycle status, whatever domain reports it.
 *
 * Args:
 *   status: The raw value, as the backend published it.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function lifecycleTone(status: string): BadgeTone {
  return LIFECYCLE[status] ?? NEUTRAL;
}

/** Where the person stands with a Composio toolkit (ADR-413); « available » draws none. */
const COMPOSIO_STATE: Readonly<Record<string, BadgeTone>> = {
  connected: 'success',
  pending: 'warning',
  error: 'destructive',
  disabled: 'secondary',
};

/**
 * Tone for the person's state with a Composio toolkit.
 *
 * Args:
 *   state: `connected`, `pending`, `error` or `disabled` (switched off: grey, inactive).
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function composioStateTone(state: string): BadgeTone {
  return COMPOSIO_STATE[state] ?? NEUTRAL;
}

/**
 * Tone for the outcome of a finished call.
 *
 * Args:
 *   outcome: `objective_met`, `partial`, `declined` or `unreachable`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function callOutcomeTone(outcome: string): BadgeTone {
  return CALL_OUTCOME[outcome] ?? NEUTRAL;
}

/**
 * Tone for the relay verdict of an owner call.
 *
 * Args:
 *   outcome: `answered`, `waiting`, `empty`, `not_owner`, `unanswered`,
 *     `call_failed`, `pending_question`, `busy`, `quota_blocked` or `failed`.
 *
 * Returns:
 *   The badge tone; neutral for anything this build does not know.
 */
export function relayOutcomeTone(outcome: string): BadgeTone {
  return RELAY_OUTCOME[outcome] ?? NEUTRAL;
}

/** Typed traits a skill card can wear. */
export type SkillTrait =
  | 'category'
  | 'always_loaded'
  | 'has_scripts'
  | 'dialogue'
  | 'has_plan_template'
  | 'channel'
  | 'third_party'
  | 'dormant';

/**
 * Skill trait badges, toned by TYPE — the same label was drifting between the
 * user gallery and the admin section before this table existed.
 */
const SKILL_TRAIT: Record<SkillTrait, BadgeTone> = {
  // Identity: the primary tint, so it follows the active theme.
  category: 'default',
  // Cost signal: an always-loaded skill occupies context permanently.
  always_loaded: 'warning',
  // Plain capabilities: facts about the skill, nothing to notice.
  has_scripts: 'secondary',
  dialogue: 'secondary',
  has_plan_template: 'secondary',
  channel: 'secondary',
  // Written outside LIA (ADR-327): a fact the reader must notice — it runs
  // isolated and draws no image, which explains a skill behaving differently.
  third_party: 'warning',
  // On but unused for a whole period (lot 14): grey is what says « dormant ».
  dormant: 'secondary',
};

/** An audit verdict of the skill library (ADR-327), least to most severe. */
const AUDIT_RISK: Record<string, BadgeTone> = {
  safe: 'success',
  low: 'info',
  medium: 'warning',
  high: 'alert',
  critical: 'destructive',
  // No verdict is an indeterminate state, never a dormant one.
  unknown: 'outline',
};

/**
 * Tone for an audit-risk badge of the skill library.
 *
 * Args:
 *   risk: The risk word the API published.
 *
 * Returns:
 *   The badge variant; an unknown word reads as « no verdict ».
 */
export function auditRiskTone(risk: string): BadgeTone {
  return AUDIT_RISK[risk] ?? 'outline';
}

/** Where an installed library skill stands against its source (ADR-327). */
const LIBRARY_UPDATE: Record<string, BadgeTone> = {
  current: 'success',
  available: 'info',
  unknown: 'outline',
};

/**
 * Tone for a library skill's update badge.
 *
 * Args:
 *   state: `current` | `available` | `unknown` as the API reports it.
 *
 * Returns:
 *   The badge variant.
 */
export function libraryUpdateTone(state: string): BadgeTone {
  return LIBRARY_UPDATE[state] ?? 'outline';
}

/** Who filled a catalogue row's capabilities (ADR-244). */
export type CapabilityProvenance = 'declared' | 'imported' | 'verified';

/**
 * Provenance badges, toned by how much the row can be TRUSTED.
 *
 * `declared` is the column defaults nobody curated — the state that made
 * ``gpt-5.2`` answer 8 192 against a real 272 000, and the reason
 * ``get_effective_context_window`` refuses to trust it. It needs attention
 * without anything being broken, which is exactly `warning`; red would report
 * a malfunction where there is only an absence of evidence.
 *
 * `imported` (corroborated by two public registries) and `verified` (a human
 * edited a registry-owned capability) are both facts about a healthy row, so
 * they take the theme tint rather than an alarm colour.
 */
const CAPABILITY_PROVENANCE: Record<CapabilityProvenance, BadgeTone> = {
  declared: 'warning',
  imported: 'info',
  verified: 'success',
};

/**
 * Tone for a capability-provenance badge.
 *
 * Args:
 *   provenance: The raw value, as the backend published it.
 *
 * Returns:
 *   The badge variant. An unrecognised value falls to the neutral tone —
 *   a provenance nobody defined must not arrive claiming to be trustworthy.
 */
export function capabilityProvenanceTone(provenance: string): BadgeTone {
  return CAPABILITY_PROVENANCE[provenance as CapabilityProvenance] ?? NEUTRAL;
}

/**
 * Tone for a skill trait badge.
 *
 * Args:
 *   trait: Which trait the badge names.
 *
 * Returns:
 *   The badge variant for that trait type.
 */
export function skillTraitTone(trait: SkillTrait): BadgeTone {
  return SKILL_TRAIT[trait];
}

/** Self-diagnostics health verdicts (spec 2026-08-27). */
const HEALTH: Record<string, BadgeTone> = {
  ok: 'success',
  degraded: 'warning',
  critical: 'alert',
  // Blindness is an indeterminate state, not a dormant one — `secondary`
  // would claim "inactive", which unknown precisely is not.
  unknown: 'outline',
};

/**
 * Tone for a platform health verdict (check or snapshot).
 *
 * Args:
 *   status: `ok` | `degraded` | `critical` | `unknown` as the API reports it.
 *
 * Returns:
 *   The badge variant; an unrecognised value reads as indeterminate.
 */
export function healthTone(status: string): BadgeTone {
  return HEALTH[status] ?? 'outline';
}

/** Incident lifecycle: open incidents wear their severity, resolved is done. */
export function incidentTone(status: string, severity: string): BadgeTone {
  if (status === 'resolved') {
    return 'success';
  }
  return severity === 'critical' ? 'alert' : 'warning';
}

/** A personal Focus assessment describes the experience, never a task completion status. */
export function focusAssessmentTone(value: string): BadgeTone {
  if (value === 'finished') return 'success';
  if (value === 'progress') return 'info';
  return value === 'difficult' ? 'warning' : NEUTRAL;
}

/**
 * Where a Focus interval stands. Only a clock that still owes time is live: a
 * closed interval is neutral whether it ran to its end or was stopped early,
 * because the spent and planned durations printed beside it already say which.
 */
const FOCUS_PHASE: Readonly<Record<string, BadgeTone>> = {
  prepared: 'default',
  active: 'info',
  paused: 'warning',
  ended: NEUTRAL,
  stopped: NEUTRAL,
  discarded: NEUTRAL,
};

/**
 * Tone for the phase of a Focus interval.
 *
 * Args:
 *   phase: `prepared`, `active`, `paused`, `ended`, `stopped` or `discarded`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function focusPhaseTone(phase: string): BadgeTone {
  return FOCUS_PHASE[phase] ?? NEUTRAL;
}

/**
 * Where a rehearsal stands. A repetition still asking something of the person
 * (prepare it, play it, read it) is live; a closed one is neutral; a retained
 * selection is the one outcome the person explicitly kept.
 */
const TRAINING_PHASE: Readonly<Record<string, BadgeTone>> = {
  preparing: 'default',
  practising: 'info',
  paused: 'warning',
  review: 'info',
  closed: NEUTRAL,
  saved: 'success',
};

/**
 * Tone for a rehearsal's phase, or `saved` for a retained selection.
 *
 * Args:
 *   phase: `preparing`, `practising`, `paused`, `review`, `closed` or `saved`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function trainingPhaseTone(phase: string): BadgeTone {
  return TRAINING_PHASE[phase] ?? NEUTRAL;
}

/**
 * Where a situation's entry level stands against the learner's: their own level and the one
 * step above (the stretch a session is built for) are live, an easier one is outlined, a
 * level two steps above warns. Grey stays for what is inactive.
 */
const LEVEL_FIT: Readonly<Record<string, BadgeTone>> = {
  below: 'outline',
  match: 'default',
  stretch: 'info',
  above: 'warning',
};

/**
 * Tone for how a situation's level fits the learner (ADR-396).
 *
 * Args:
 *   fit: `below`, `match`, `stretch` or `above`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function levelFitTone(fit: string): BadgeTone {
  return LEVEL_FIT[fit] ?? NEUTRAL;
}

/**
 * Where a notebook entry's memory stands (ADR-396): every state still reviewed is live, the
 * ripest the success tone; an entry set aside as already known leaves the reviews, the one
 * inactive state, and only it is grey.
 */
const MEMORY_STATE: Readonly<Record<string, BadgeTone>> = {
  new: 'outline',
  learning: 'info',
  review: 'default',
  mature: 'success',
  known: 'secondary',
};

/**
 * Tone for a notebook entry's memory state.
 *
 * Args:
 *   state: `new`, `learning`, `review`, `mature` or `known`.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function memoryStateTone(state: string): BadgeTone {
  return MEMORY_STATE[state] ?? NEUTRAL;
}

/**
 * How one exercise answer was graded (ADR-396): locally (`exact`, `close`, `typo`, `wrong`), or
 * by the coach for a translation (`correct`, `partial`, `incorrect`); one waiting for the coach
 * is outlined, still live, and one a closed set will never have graded is grey, inactive. A
 * set's summary counts them by outcome (`right`, `nearly`, `wrong`, `awaiting`, `ungraded`), in
 * the tone of the answers it counts.
 */
const ANSWER_GRADE: Readonly<Record<string, BadgeTone>> = {
  exact: 'success',
  correct: 'success',
  right: 'success',
  close: 'info',
  typo: 'info',
  partial: 'info',
  nearly: 'info',
  wrong: 'warning',
  incorrect: 'warning',
  pending: 'outline',
  awaiting: 'outline',
  ungraded: 'secondary',
};

/**
 * Tone for an exercise answer's grade, verdict or outcome.
 *
 * Args:
 *   grade: A local grade, a coach's verdict, `pending`, or a summary's outcome.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function answerGradeTone(grade: string): BadgeTone {
  return ANSWER_GRADE[grade] ?? NEUTRAL;
}

/** The answer a review rating stands for: Easy and Good are right, Hard near, Again missed. */
const RATING_GRADE: Readonly<Record<number, string>> = {
  4: 'exact',
  3: 'exact',
  2: 'close',
  1: 'wrong',
};

/**
 * Tone for a reviewed card's rating (ADR-396), in the tone of the answer it stands for.
 *
 * Args:
 *   rating: Again (1), Hard (2), Good (3) or Easy (4).
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function reviewRatingTone(rating: number): BadgeTone {
  const grade = RATING_GRADE[rating];
  return grade ? answerGradeTone(grade) : NEUTRAL;
}

/** Fewer corrections of a kind is progress; more is worth a look; the same is steady. */
const CORRECTION_TREND: Readonly<Record<string, BadgeTone>> = {
  fewer: 'success',
  more: 'warning',
  same: 'outline',
};

/**
 * Tone for how often a kind of correction came back lately (ADR-396).
 *
 * Args:
 *   direction: `fewer`, `more` or `same` than in the sessions before.
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function correctionTrendTone(direction: string): BadgeTone {
  return CORRECTION_TREND[direction] ?? NEUTRAL;
}

/** A debrief's verdict on an objective, or on a reviewed word's use in the conversation. */
const DEBRIEF_VERDICT: Readonly<Record<string, BadgeTone>> = {
  met: 'success',
  correct: 'success',
  partial: 'info',
  attempted: 'info',
  unresolved: 'warning',
  no_evidence: 'outline',
  not_used: 'outline',
};

/**
 * Tone for a language debrief's verdict (ADR-396). What the learner's words did not show is
 * outlined, never red: no evidence is not a failure.
 *
 * Args:
 *   verdict: an objective's (`met`, `partial`, `unresolved`, `no_evidence`) or a reuse's
 *     (`correct`, `attempted`, `not_used`).
 *
 * Returns:
 *   The badge variant; neutral for anything this build does not know.
 */
export function debriefVerdictTone(verdict: string): BadgeTone {
  return DEBRIEF_VERDICT[verdict] ?? NEUTRAL;
}

/** Where an account a model lives in stands: at work, at rest, held by a limit, or stopped. */
const RESIDENT_STATE: Readonly<Record<ResidentState, BadgeTone>> = {
  in_session: 'success',
  asleep: 'default',
  blocked: 'warning',
  paused: NEUTRAL,
  off: NEUTRAL,
};

/** Tone for the state of an account a model lives in (spec 2026-12-22). */
export function residentStateTone(state: ResidentState): BadgeTone {
  return RESIDENT_STATE[state];
}

/** A rest is the ordinary end; whatever cut a session before it is worth a look. */
const SESSION_END: Readonly<Record<SessionEnd, BadgeTone>> = {
  rested: 'success',
  step_cap: 'warning',
  no_gesture: 'warning',
  quota_blocked: 'warning',
  refused: 'warning',
  truncated: 'warning',
  failed: 'destructive',
  stopped: NEUTRAL,
  abandoned: 'warning',
};

/** Tone for how a session of such an account ended; an administrator's stop is no alarm. */
export function sessionEndTone(ending: SessionEnd): BadgeTone {
  return SESSION_END[ending];
}
