/**
 * What the guide says of the application in plain words, held to its source.
 *
 * A reference (`[[setting:…]]`) renames itself; a plain word does not. « Two
 * weeks », « a dollar sign », « in French only » would stay written, in six
 * languages, after the application changed. Each such fact stands here beside
 * its source and the passages that state it, so that changing the source names
 * what to rewrite. What a new account starts with is held on the API's side
 * (`apps/api/tests/unit/test_user_guide_defaults_guard.py`).
 *
 * Where a control stands on a screen is held by no test: whoever moves one
 * rereads its chapter (`docs/technical/USER_GUIDE.md`).
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { isTranslationTree } from '@/i18n/scoped-translations';
import { WAKE_MODEL_STATUS } from '@/lib/audio/wake-word/manifest';
import { WAKE_PHRASES } from '@/lib/audio/wake-word/phrases';
import { MAIL_WATCH_DAYS } from '@/lib/mail-watch';
import { searchWords } from '@/lib/utils';
import { CALENDAR_VIEWS } from '@/lib/workbench/calendar/preferences';

import { guideFile } from './catalogue';

const source = (...path: readonly string[]): string =>
  readFileSync(join(process.cwd(), 'src', ...path), 'utf8');

interface Fact {
  /** What the passages say, in plain words. */
  says: string;
  passages: readonly string[];
  /** What the application holds today, and what it held when the passages were written. */
  today: unknown;
  written: unknown;
}

const FACTS: readonly Fact[] = [
  {
    says: 'a reply is watched for during two weeks',
    passages: ['chapters.mail.tips.1'],
    today: MAIL_WATCH_DAYS,
    written: 14,
  },
  {
    says: 'the wake word « Dis LIA » exists in French alone, on trial',
    passages: ['chapters.voice.settings.voice-mode'],
    today: { models: WAKE_MODEL_STATUS, phrase: WAKE_PHRASES.fr },
    written: { models: { fr: 'beta' }, phrase: 'Dis LIA' },
  },
  {
    says: 'the calendar of the Tools shows a day, a week or a month',
    passages: ['chapters.planning.steps.3.text'],
    today: CALENDAR_VIEWS.filter(view => view !== 'agenda'),
    written: ['day', 'week', 'month'],
  },
  {
    says: 'a dollar sign, at the top of a large screen, shows what LIA costs',
    passages: ['chapters.workboard.tips.1', 'chapters.trust.cases.2.then'],
    today: {
      sign: /<CircleDollarSign\b/.test(source('components', 'tokens-display-toggle.tsx')),
      largeScreen: /"hidden 2xl:flex">\s*<TokensDisplayToggle\b/.test(
        source('app', '[lng]', 'dashboard', 'DashboardLayoutClient.tsx')
      ),
    },
    written: { sign: true, largeScreen: true },
  },
  {
    says: 'a triangle beside a routine runs it at once',
    passages: ['chapters.routines.steps.2.text'],
    today: /'scheduled_actions\.test_now'\s*\),\s*icon: Play,/.test(
      source('components', 'settings', 'ScheduledActionsSettings.tsx')
    ),
    written: true,
  },
  {
    // The server looks for each word the page cuts a search into (ADR-417).
    says: 'the search of the chat finds the messages holding every word typed, in any order',
    passages: ['chapters.chat.tips.1'],
    today: searchWords('toiture - devis'),
    written: ['toiture', 'devis'],
  },
];

function passage(path: string): unknown {
  return path
    .split('.')
    .reduce<unknown>(
      (node, part) =>
        Array.isArray(node) ? node[Number(part)] : isTranslationTree(node) ? node[part] : undefined,
      guideFile('fr')
    );
}

describe('what the guide says in plain words', () => {
  it.each(FACTS)('$says', ({ today, written, passages }) => {
    expect(
      today,
      `The guide says otherwise. Rewrite ${passages.join(', ')} in French ` +
        '(src/data/user-guide/text/fr.json), then the five translations and their stamp: ' +
        'docs/technical/USER_GUIDE.md.'
    ).toEqual(written);
  });

  it('names passages the guide has', () => {
    const named = FACTS.flatMap(fact => fact.passages);
    expect(named.filter(path => typeof passage(path) !== 'string')).toEqual([]);
  });
});
