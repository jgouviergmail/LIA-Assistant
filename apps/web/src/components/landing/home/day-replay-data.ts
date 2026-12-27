/**
 * The three replayed days of the home page, as structure: which moments, in which order, who
 * speaks first and whether a card shows buttons. Their words live in the locales under
 * `landing.home.day.moments.<id>` (time, caption, ask when the person speaks first, answer,
 * card_title, card_lines and actions as `|`-separated lists); its cost is a number here, written
 * in the page's language when it is shown.
 */

import type { DayId, MomentKind } from './DayReplay';

/** One moment's structure. */
export interface DayMomentSpec {
  id: string;
  kind: MomentKind;
  initiative: 'person' | 'lia';
  /** The card draws buttons (a draft or a call to approve, a page handed over). */
  withActions: boolean;
  /** What the answer costs, in euros. */
  cost: number;
}

export const DAY_SPECS: readonly { id: DayId; moments: readonly DayMomentSpec[] }[] = [
  {
    id: 'work',
    moments: [
      { id: 'work_brief', kind: 'brief', initiative: 'lia', withActions: false, cost: 0.003 },
      { id: 'work_claire', kind: 'person', initiative: 'person', withActions: false, cost: 0.004 },
      { id: 'work_report', kind: 'approval', initiative: 'person', withActions: true, cost: 0.002 },
      { id: 'work_routine', kind: 'routine', initiative: 'lia', withActions: false, cost: 0.003 },
    ],
  },
  {
    id: 'family',
    moments: [
      { id: 'family_weather', kind: 'weather', initiative: 'lia', withActions: false, cost: 0.001 },
      { id: 'family_dinner', kind: 'peers', initiative: 'person', withActions: false, cost: 0.003 },
      { id: 'family_garage', kind: 'call', initiative: 'person', withActions: true, cost: 0.002 },
      {
        id: 'family_birthday',
        kind: 'birthday',
        initiative: 'lia',
        withActions: false,
        cost: 0.001,
      },
    ],
  },
  {
    id: 'personal',
    moments: [
      { id: 'me_radio', kind: 'radio', initiative: 'person', withActions: false, cost: 0.012 },
      { id: 'me_browser', kind: 'browser', initiative: 'person', withActions: true, cost: 0.006 },
      { id: 'me_tv', kind: 'media', initiative: 'person', withActions: false, cost: 0.003 },
      { id: 'me_journal', kind: 'journal', initiative: 'lia', withActions: false, cost: 0.002 },
    ],
  },
];
