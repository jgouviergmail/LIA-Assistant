/**
 * One place decides which badge tone a status deserves.
 *
 * Before this module, three components each carried their own
 * `Record<string, string>` of Tailwind classes for the same job — a status
 * label. They drifted in three ways at once, all of them visible:
 *
 *  - `high` and `medium` both rendered as a 10 %-opacity tint, and the two
 *    tokens they use are 23° apart in OKLCH hue (`--color-destructive` at 27°,
 *    `--color-warning` at 50°). At that opacity the reader cannot tell them
 *    apart — measured on real data: 89 `high` and 113 `medium` rows that all
 *    looked the same;
 *  - the classes were hand-written, so none of them went through the
 *    design-system contrast guard that covers `Badge`'s variants across five
 *    themes × light/dark;
 *  - a fourth status added by the backend fell through to whatever the map's
 *    fallback happened to be.
 *
 * The fix is not another map: it is to name the TONE and let `Badge` render
 * it, so a status label is the same object everywhere and inherits the guard.
 * Density carries the hierarchy that hue alone could not — `destructive` is a
 * solid fill, `warning` a tint, `secondary` neutral.
 */

import { describe, it, expect } from 'vitest';

import {
  answerGradeTone,
  callOutcomeTone,
  commandOutcomeTone,
  correctionTrendTone,
  debriefVerdictTone,
  focusPhaseTone,
  levelFitTone,
  memoryStateTone,
  relayOutcomeTone,
  trainingPhaseTone,
  skillTraitTone,
  directionTone,
  residentStateTone,
  sessionEndTone,
  lifecycleTone,
  outcomeTone,
  priorityTone,
  reviewRatingTone,
  type BadgeTone,
} from '../status-tone';
import type { SessionEnd } from '@/types/residents';

/** Every tone this module may return must exist as a `Badge` variant. */
const BADGE_VARIANTS: readonly BadgeTone[] = [
  'default',
  'alert',
  'secondary',
  'success',
  'destructive',
  'warning',
  'info',
  'outline',
] as const;

describe('priorityTone', () => {
  it('separates the three levels by DENSITY, not by hue alone', () => {
    // `alert` FILLS (saturated ground, light text), `warning` tints,
    // `secondary` stays neutral. Measured on screen: `destructive` and
    // `warning` are both PALE grounds — red-100 against warning/10 — so
    // "haute" and "moyenne" still read as one level. A solid fill is the only
    // difference that survives two hues 23° apart in OKLCH.
    expect(priorityTone('high')).toBe('alert');
    expect(priorityTone('medium')).toBe('warning');
    expect(priorityTone('low')).toBe('secondary');
  });

  it('gives an unknown level the neutral tone, never an alarming one', () => {
    // A priority the backend adds later must not arrive shouting: reading
    // "critical" as red because it is unknown would be an invented claim.
    expect(priorityTone('critical')).toBe('secondary');
    expect(priorityTone('')).toBe('secondary');
  });

  it('puts the workboard urgent level in the ATTENTION family (ADR-276)', () => {
    // A fourth level arrived with the workboard, and an unknown one renders
    // GREY — which the owner rule reserves for INACTIVE elements. The most
    // urgent ticket on the board was the one badge that said "dormant".
    //
    // It shares `alert` with `high` on purpose: the measurement above forbids
    // demoting `high` to a pale tint (destructive/10 and warning/10 read as one
    // level), and there is no ground above the single solid one. The two top
    // levels therefore share the family and are told apart by their WORD, which
    // the badge already carries.
    expect(priorityTone('urgent')).toBe('alert');
  });

  it('leaves the three heartbeat levels exactly where they were', () => {
    // The addition above is purely additive: `HeartbeatHistory` is the only
    // other reader of this table, and nothing it renders may move.
    expect(priorityTone('high')).toBe('alert');
    expect(priorityTone('medium')).toBe('warning');
    expect(priorityTone('low')).toBe('secondary');
  });
});

describe('outcomeTone', () => {
  it('tells apart what produced a belief, what confirmed it and what doubted it', () => {
    expect(outcomeTone('origin')).toBe('info');
    expect(outcomeTone('evidence')).toBe('success');
    expect(outcomeTone('contradiction')).toBe('warning');
  });

  it('falls back to neutral for an outcome this build does not know', () => {
    expect(outcomeTone('speculation')).toBe('secondary');
  });
});

describe('directionTone', () => {
  it('separates what you sent from what you received', () => {
    // The single most-asked-for distinction in a timeline: at a glance, which
    // side of the exchange a line belongs to.
    expect(directionTone('sent')).toBe('info');
    expect(directionTone('received')).toBe('success');
  });

  it('stays neutral when the direction is unknown', () => {
    expect(directionTone('unknown')).toBe('secondary');
  });
});

describe('every tone is renderable', () => {
  it('returns only tones `Badge` declares', () => {
    const produced = [
      priorityTone('high'),
      priorityTone('medium'),
      priorityTone('low'),
      priorityTone('nope'),
      outcomeTone('origin'),
      outcomeTone('evidence'),
      outcomeTone('contradiction'),
      outcomeTone('nope'),
      directionTone('sent'),
      directionTone('received'),
      directionTone('nope'),
    ];

    for (const tone of produced) {
      expect(BADGE_VARIANTS).toContain(tone);
    }
  });
});

/**
 * The lifecycle vocabulary — the half of the problem ADR-205 did not reach.
 *
 * `priorityTone` fixed ONE family of statuses. Every other screen kept
 * deciding on its own, and the same meaning ended up wearing three different
 * colours: "running fine" was `default` (blue) on MCP servers and scheduled
 * actions, `success` (green) on Drive sources, documents and spaces, and plain
 * GREY on recent calls — where `failed` and `completed` were, as a result,
 * indistinguishable. "In flight" was `info` on Drive, `outline` on actions and
 * documents, and an inline blue tint on calls.
 *
 * Statuses are not per-screen inventions: `error`, `completed`, `active`,
 * `syncing`, `pending` mean the same thing wherever the backend emits them. So
 * ONE table maps that shared vocabulary to a tone, and a screen only adds a
 * mapping when its domain genuinely names something new.
 */
describe('lifecycleTone', () => {
  it('carries the effect register, which had its own map', () => {
    // `EffectsJournal` kept a private `toneFor` — the per-screen table this
    // module exists to end (2026-09-07). It rendered « Effectuée » in the
    // theme colour rather than as a success, and « En cours » in grey rather
    // than as in-flight, so the register disagreed with every other surface
    // reporting the same three facts.
    expect(lifecycleTone('succeeded')).toBe('success');
    expect(lifecycleTone('failed')).toBe('destructive');
    expect(lifecycleTone('claimed')).toBe('info');
  });

  it('tells an answered discussion from one set aside or lapsed', () => {
    expect(lifecycleTone('pending')).toBe('info');
    expect(lifecycleTone('engaged')).toBe('success');
    // Set aside or lapsed: inactive, never an alarm.
    expect(lifecycleTone('dismissed')).toBe('secondary');
    expect(lifecycleTone('expired')).toBe('secondary');
  });

  it('carries the five states of an operations run (ADR-408)', () => {
    // Recorded, not yet confirmed by its host: in flight, like « running » —
    // the fallback would have drawn a live run in the grey of the inactive.
    expect(lifecycleTone('starting')).toBe('info');
    expect(lifecycleTone('running')).toBe('info');
    expect(lifecycleTone('succeeded')).toBe('success');
    expect(lifecycleTone('failed')).toBe('destructive');
    // No result nobody will ever read: the record is incomplete, nothing is broken.
    expect(lifecycleTone('lost')).toBe('warning');
  });
});

describe('commandOutcomeTone', () => {
  it('says a refused command as what needs the person, never as an incident nor as inert', () => {
    expect(commandOutcomeTone('ran')).toBe('success');
    expect(commandOutcomeTone('failed')).toBe('destructive');
    // Nothing is broken, and it is not idle either: the rules held it back and the
    // person may have to decide (grey is reserved for what is inactive).
    expect(commandOutcomeTone('refused')).toBe('warning');
    // It never started: inert.
    expect(commandOutcomeTone('never')).toBe('secondary');
  });

  it('asks for a look at a command a cut run could not account for', () => {
    expect(commandOutcomeTone('unknown')).toBe('warning');
  });

  it('keeps an outcome this build does not know neutral', () => {
    expect(commandOutcomeTone('a-newer-outcome')).toBe('secondary');
  });

  it('gives the seven workboard columns a tone, and never grey to a live one', () => {
    // Four of the seven were unknown to this table (ADR-276) and fell to the
    // neutral fallback — so « à faire », « en attente » and « en validation »,
    // all of them live work, wore the badge the owner rule reserves for
    // INACTIVE elements.
    //
    // `idea` is the exception that proves the family's own definition: nothing
    // is happening and nothing is wrong, which is what `secondary` says.
    expect(lifecycleTone('idea')).toBe('secondary');
    // A live trait with no semantic family takes the theme colour.
    expect(lifecycleTone('todo')).toBe('default');
    expect(lifecycleTone('in_progress')).toBe('info');
    // It needs the person; nothing is broken.
    expect(lifecycleTone('waiting')).toBe('warning');
    // It just happened and awaits a reading.
    expect(lifecycleTone('validating')).toBe('info');
    expect(lifecycleTone('done')).toBe('success');
    expect(lifecycleTone('cancelled')).toBe('secondary');
  });

  it('reads a refusal as a decision, never as an incident', () => {
    // Same rule as a paused habit: the person (or the gate) said no. Red
    // would report a malfunction where none occurred.
    expect(lifecycleTone('refused')).toBe('secondary');
  });

  it('reads an interrupted effect as needing attention, not as a failure', () => {
    // « Interrompue »: the turn stopped mid-flight, so the record is
    // incomplete — that is a warning, and it is not the same thing as a call
    // that ran and failed.
    expect(lifecycleTone('abandoned')).toBe('warning');
    expect(lifecycleTone('abandoned')).not.toBe(lifecycleTone('failed'));
  });

  it('gives every effect status a tone, and no two families the same one', () => {
    // The whole EffectStatus union, so a sixth value cannot ship unmapped and
    // land on the neutral fallback in silence.
    const tones = ['succeeded', 'failed', 'refused', 'claimed', 'abandoned', 'waiting'].map(
      lifecycleTone
    );
    expect(new Set(tones).size).toBe(5);
  });

  it('separates a failure from a success — the defect that started this', () => {
    // Recent calls rendered both as the same grey pill.
    expect(lifecycleTone('failed')).not.toBe(lifecycleTone('completed'));
    expect(lifecycleTone('failed')).toBe('destructive');
    expect(lifecycleTone('completed')).toBe('success');
  });

  it('gives one tone per semantic family, across every domain', () => {
    // Succeeded / running.
    for (const status of ['active', 'completed', 'connected', 'succeeded', 'ready']) {
      expect(lifecycleTone(status)).toBe('success');
    }
    // In flight.
    for (const status of [
      'dialing',
      'in_progress',
      'executing',
      'syncing',
      'processing',
      'reindexing',
      'pending',
    ]) {
      expect(lifecycleTone(status)).toBe('info');
    }
    // Failed.
    for (const status of ['error', 'failed']) {
      expect(lifecycleTone(status)).toBe('destructive');
    }
    // Needs attention, but not broken.
    for (const status of ['auth_required', 'partial', 'degraded']) {
      expect(lifecycleTone(status)).toBe('warning');
    }
    // Inert: nothing happened, nothing is wrong.
    for (const status of ['inactive', 'disabled', 'idle', 'cancelled', 'no_answer', 'voicemail']) {
      expect(lifecycleTone(status)).toBe('secondary');
    }
  });

  it('renders an unknown status NEUTRAL, never alarming', () => {
    // A status the backend adds later must not arrive shouting.
    expect(lifecycleTone('quantum_entangled')).toBe('secondary');
    expect(lifecycleTone('')).toBe('secondary');
  });

  it('never returns the solid `alert` fill', () => {
    // `alert` is reserved for the priority hierarchy (ADR-205), where two pale
    // tints could not be told apart. A lifecycle status is not an alarm.
    const every = [
      'active',
      'completed',
      'connected',
      'succeeded',
      'dialing',
      'in_progress',
      'executing',
      'syncing',
      'processing',
      'pending',
      'error',
      'failed',
      'auth_required',
      'partial',
      'degraded',
      'inactive',
      'disabled',
      'idle',
      'cancelled',
      'no_answer',
      'voicemail',
      'unknown',
    ];
    for (const status of every) expect(lifecycleTone(status)).not.toBe('alert');
  });
});

describe('callOutcomeTone', () => {
  it('reads a refusal as a fact, not as a failure', () => {
    // A callee who declines is a normal outcome of a phone call. Painting it
    // red would tell the reader something went wrong when nothing did.
    expect(callOutcomeTone('declined')).toBe('secondary');
    expect(callOutcomeTone('unreachable')).toBe('secondary');
  });

  it('distinguishes a met objective from a partial one', () => {
    expect(callOutcomeTone('objective_met')).toBe('success');
    expect(callOutcomeTone('partial')).toBe('warning');
  });

  it('renders an unknown outcome NEUTRAL', () => {
    expect(callOutcomeTone('renegotiated')).toBe('secondary');
  });
});

describe('relayOutcomeTone', () => {
  it('reads a call nobody picked up as a normal end, and a line that failed as a failure', () => {
    // Production 2026-09-16: a call that died at pickup was drawn as « someone
    // else answered ». The two are told apart now, and toned accordingly.
    expect(relayOutcomeTone('unanswered')).toBe('secondary');
    expect(relayOutcomeTone('not_owner')).toBe('secondary');
    expect(relayOutcomeTone('call_failed')).toBe('destructive');
  });

  it('paints the turn that ran green and the drafts it left warning', () => {
    expect(relayOutcomeTone('answered')).toBe('success');
    expect(relayOutcomeTone('waiting')).toBe('warning');
  });

  it('renders an unknown outcome NEUTRAL', () => {
    expect(relayOutcomeTone('relayed_by_pigeon')).toBe('secondary');
  });
});

/**
 * Skill trait badges — the same label was already drifting between the user
 * gallery and the admin section (`always_loaded` secondary here, outline
 * there). Traits are typed, so the TYPE decides the tone:
 *
 *  - identity (the category)      -> primary tint, follows the theme
 *  - cost signal (always loaded)  -> warning — it occupies context permanently
 *  - plain capability             -> neutral
 */
describe('skillTraitTone', () => {
  it('tones by trait type', () => {
    expect(skillTraitTone('category')).toBe('default');
    expect(skillTraitTone('always_loaded')).toBe('warning');
    for (const trait of ['has_scripts', 'dialogue', 'has_plan_template', 'channel'] as const) {
      expect(skillTraitTone(trait)).toBe('secondary');
    }
  });

  it('greys a dormant skill: grey says inactive, nothing else', () => {
    expect(skillTraitTone('dormant')).toBe('secondary');
  });
});

/**
 * Focus intervals and rehearsals — two screens that each printed their phase
 * as a line of grey text, so a paused clock read like a finished one.
 *
 * What decides the tone is whether the phase still asks something of the
 * person. A closed one is neutral: grey says inactive, nothing else, and the
 * spent and planned times printed beside it already say how it closed.
 */
describe('focusPhaseTone', () => {
  it('marks a clock that still owes time and greys a closed one', () => {
    expect(focusPhaseTone('prepared')).toBe('default');
    expect(focusPhaseTone('active')).toBe('info');
    expect(focusPhaseTone('paused')).toBe('warning');
    for (const closed of ['ended', 'stopped', 'discarded']) {
      expect(focusPhaseTone(closed)).toBe('secondary');
    }
  });

  it('renders an unknown phase NEUTRAL', () => {
    expect(focusPhaseTone('suspended_by_owl')).toBe('secondary');
  });
});

describe('trainingPhaseTone', () => {
  it('marks a rehearsal still asking for something and greys a closed one', () => {
    expect(trainingPhaseTone('preparing')).toBe('default');
    expect(trainingPhaseTone('practising')).toBe('info');
    expect(trainingPhaseTone('paused')).toBe('warning');
    expect(trainingPhaseTone('review')).toBe('info');
    expect(trainingPhaseTone('closed')).toBe('secondary');
  });

  it('says a retained selection is the outcome the person kept', () => {
    expect(trainingPhaseTone('saved')).toBe('success');
  });

  it('renders an unknown phase NEUTRAL', () => {
    expect(trainingPhaseTone('encore')).toBe('secondary');
  });

  it('returns only tones `Badge` declares', () => {
    const phases = ['preparing', 'practising', 'paused', 'review', 'closed', 'saved', 'nope'];
    for (const phase of phases) {
      expect(BADGE_VARIANTS).toContain(trainingPhaseTone(phase));
      expect(BADGE_VARIANTS).toContain(focusPhaseTone(phase));
    }
  });
});

describe('levelFitTone', () => {
  it('lights the level a session is built for and warns two steps above', () => {
    expect(levelFitTone('match')).toBe('default');
    expect(levelFitTone('stretch')).toBe('info');
    expect(levelFitTone('above')).toBe('warning');
  });

  it('outlines an easier situation and never greys a live choice', () => {
    expect(levelFitTone('below')).toBe('outline');
    for (const fit of ['below', 'match', 'stretch', 'above'])
      expect(levelFitTone(fit)).not.toBe('secondary');
  });
});

describe('debriefVerdictTone', () => {
  it('reads an objective met or a word used well as a success', () => {
    expect(debriefVerdictTone('met')).toBe('success');
    expect(debriefVerdictTone('correct')).toBe('success');
    expect(debriefVerdictTone('partial')).toBe('info');
    expect(debriefVerdictTone('unresolved')).toBe('warning');
  });

  it('never paints the absence of evidence as a failure', () => {
    expect(debriefVerdictTone('no_evidence')).toBe('outline');
    expect(debriefVerdictTone('not_used')).toBe('outline');
    expect(BADGE_VARIANTS).toContain(debriefVerdictTone('anything'));
  });
});

describe('memoryStateTone', () => {
  it('lights every word still reviewed and greys the one set aside as known', () => {
    expect(memoryStateTone('mature')).toBe('success');
    expect(memoryStateTone('review')).toBe('default');
    expect(memoryStateTone('learning')).toBe('info');
    expect(memoryStateTone('new')).toBe('outline');
    expect(memoryStateTone('known')).toBe('secondary');
    for (const state of ['new', 'learning', 'review', 'mature'])
      expect(memoryStateTone(state)).not.toBe('secondary');
  });
});

describe('answerGradeTone', () => {
  it('reads a right answer, local or the coach own, as a success', () => {
    expect(answerGradeTone('exact')).toBe('success');
    expect(answerGradeTone('correct')).toBe('success');
  });

  it('reads an answer almost right as information and a wrong one as a warning', () => {
    expect(answerGradeTone('close')).toBe('info');
    expect(answerGradeTone('typo')).toBe('info');
    expect(answerGradeTone('partial')).toBe('info');
    expect(answerGradeTone('wrong')).toBe('warning');
    expect(answerGradeTone('incorrect')).toBe('warning');
  });

  it('outlines a translation still waiting for the coach, never greying it', () => {
    expect(answerGradeTone('pending')).toBe('outline');
  });

  it('gives a set summary the tone of the answers it counts', () => {
    expect(answerGradeTone('right')).toBe(answerGradeTone('exact'));
    expect(answerGradeTone('nearly')).toBe(answerGradeTone('close'));
    expect(answerGradeTone('awaiting')).toBe(answerGradeTone('pending'));
  });

  it('greys a translation nobody will grade any more: the session is closed, the act inactive', () => {
    expect(answerGradeTone('ungraded')).toBe('secondary');
  });
});

describe('reviewRatingTone', () => {
  it('rates a recalled card as the answer it stands for, a forgotten one as a warning', () => {
    expect(reviewRatingTone(4)).toBe('success');
    expect(reviewRatingTone(3)).toBe(answerGradeTone('exact'));
    expect(reviewRatingTone(2)).toBe(answerGradeTone('close'));
    expect(reviewRatingTone(1)).toBe(answerGradeTone('wrong'));
  });
});

describe('correctionTrendTone', () => {
  it('reads fewer corrections as progress, more as a warning, the same as steady', () => {
    expect(correctionTrendTone('fewer')).toBe('success');
    expect(correctionTrendTone('more')).toBe('warning');
    expect(correctionTrendTone('same')).toBe('outline');
  });
});

describe('residentStateTone', () => {
  it('tells an account at work, one at rest and one its limits hold', () => {
    expect(residentStateTone('in_session')).toBe('success');
    expect(residentStateTone('asleep')).toBe('default');
    expect(residentStateTone('blocked')).toBe('warning');
  });

  it('greys the one an administrator stopped', () => {
    expect(residentStateTone('paused')).toBe('secondary');
    expect(residentStateTone('off')).toBe('secondary');
  });
});

describe('sessionEndTone', () => {
  it('reads a rest as the ordinary end, and a failure as one', () => {
    expect(sessionEndTone('rested')).toBe('success');
    expect(sessionEndTone('failed')).toBe('destructive');
  });

  it('warns of a session cut before its rest, and greys one an administrator stopped', () => {
    const cut: SessionEnd[] = [
      'step_cap',
      'no_gesture',
      'quota_blocked',
      'refused',
      'truncated',
      'abandoned',
    ];
    for (const ending of cut) {
      expect(sessionEndTone(ending), ending).toBe('warning');
    }
    expect(sessionEndTone('stopped')).toBe('secondary');
  });
});
