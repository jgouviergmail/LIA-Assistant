/**
 * Unconfigured briefing cards (W7).
 *
 * The rule under test is narrow and consequential: a card the user WANTS but
 * that has no source must be named, and a card the user HID must stay silent.
 * Getting the second half wrong would nag people about features they turned
 * off — the exact noise this line exists to avoid.
 *
 * The mapping itself is checked against the backend contract: every section the
 * app declares has an entry, and the ones that can never be `not_configured`
 * are pinned as such rather than left to chance.
 */

import { describe, it, expect } from 'vitest';

import {
  INSTANCE_GATED_SECTIONS,
  PERSON_FIXABLE_ONLY,
  SECTION_SETTINGS_TARGET,
  assertSettingsTargetCompleteness,
  unconfiguredCards,
} from '../briefing-setup';
import { SETTINGS_SECTIONS } from '../settings-sections';
import {
  BRIEFING_SECTION_NAMES,
  type BriefingSection,
  type CardsBundle,
  type CardSection,
} from '@/types/briefing';

/** A bundle where every named section is `not_configured` and the rest is ok. */
function bundle(notConfigured: readonly BriefingSection[]): CardsBundle {
  const section = (name: BriefingSection): CardSection<never> => ({
    status: notConfigured.includes(name) ? 'not_configured' : 'ok',
    data: null,
    generated_at: '2026-07-26T08:00:00Z',
    error_code: notConfigured.includes(name) ? 'connector_not_configured' : null,
    error_message: null,
    from_cache: false,
    stale_generated_at: null,
    last_attempt_at: null,
  });
  return {
    weather: section('weather'),
    agenda: section('agenda'),
    mails: section('mails'),
    birthdays: section('birthdays'),
    health: section('health'),
    reminders: section('reminders'),
    tasks: section('tasks'),
    documents: section('documents'),
    for_you: section('for_you'),
    workboard: section('workboard'),
    sms: section('sms'),
    media: section('media'),
    news: section('news'),
  };
}

const ALL = [...BRIEFING_SECTION_NAMES];

describe('unconfiguredCards', () => {
  it('only offers News sources when the person can configure them', () => {
    const cards = bundle(['news']);
    expect(unconfiguredCards(cards, ALL)).toEqual([]);
    cards.news = {
      ...cards.agenda,
      data: null,
      status: 'not_configured',
      error_code: 'news_sources_not_configured',
    };
    expect(unconfiguredCards(cards, ALL)).toEqual([{ section: 'news', target: 'news' }]);
    expect(
      unconfiguredCards(
        cards,
        ALL.filter(name => name !== 'news')
      )
    ).toEqual([]);
  });
  it('does not ask a person to configure SMS disabled by the instance', () => {
    expect(unconfiguredCards(bundle(['sms']), ALL)).toEqual([]);
  });

  it('names nothing when everything is configured', () => {
    expect(unconfiguredCards(bundle([]), ALL)).toEqual([]);
  });

  it('names a card that has no source', () => {
    expect(unconfiguredCards(bundle(['agenda']), ALL)).toEqual([
      { section: 'agenda', target: 'connectors' },
    ]);
  });

  it('stays silent about a card the user hid', () => {
    // The whole point: someone who hid the health card must never be asked to
    // configure it.
    const visible = ALL.filter(section => section !== 'health');
    expect(unconfiguredCards(bundle(['health']), visible)).toEqual([]);
  });

  it('keeps the grid order rather than a table order', () => {
    const visible: BriefingSection[] = ['mails', 'weather', 'agenda'];
    const cards = bundle(['weather', 'agenda', 'mails']);
    (cards.weather as { error_code: string }).error_code = 'location_not_configured';
    expect(unconfiguredCards(cards, visible)).toEqual([
      { section: 'mails', target: 'connectors' },
      { section: 'weather', target: 'location' },
      { section: 'agenda', target: 'connectors' },
    ]);
  });

  it('sends a weather card that misses the address to the location settings', () => {
    // Since ADR-307 the weather has a provider of its own: what a new account
    // lacks is its address, and the connectors page has nothing to offer it.
    const cards = bundle(['weather', 'agenda']);
    (cards.weather as { error_code: string }).error_code = 'location_not_configured';
    expect(unconfiguredCards(cards, ALL)).toEqual([
      { section: 'weather', target: 'location' },
      { section: 'agenda', target: 'connectors' },
    ]);
  });

  it('keeps a weather card the instance withholds out of the hint', () => {
    // The provider is the instance's Google Weather (ADR-307): withheld, it is
    // nothing the person could switch on, and no page would offer it.
    expect(unconfiguredCards(bundle(['weather']), ALL)).toEqual([]);
    expect(PERSON_FIXABLE_ONLY.get('weather')).toBe('location_not_configured');
  });

  it('sends the health card to its own settings section', () => {
    // health is gated by a toggle, not by a connector — sending the user to the
    // connectors page would be a dead end.
    expect(unconfiguredCards(bundle(['health']), ALL)).toEqual([
      { section: 'health', target: 'health-metrics' },
    ]);
  });

  it('never names a card the instance switched off', () => {
    // The workboard is `not_configured` only when an operator switched it off:
    // naming it would ask the person to configure what they cannot.
    expect(unconfiguredCards(bundle(['workboard', 'agenda']), ALL)).toEqual([
      { section: 'agenda', target: 'connectors' },
    ]);
  });

  it('survives a missing payload', () => {
    // First paint, or a failed fetch: no bundle, nothing to claim.
    expect(unconfiguredCards(undefined, ALL)).toEqual([]);
  });

  it('ignores statuses that are not a missing configuration', () => {
    // `empty` and `error` have their own in-card treatments; hijacking them
    // here would double up the message.
    const mixed = bundle([]);
    mixed.agenda.status = 'empty';
    mixed.mails.status = 'error';
    expect(unconfiguredCards(mixed, ALL)).toEqual([]);
  });
});

describe('SECTION_SETTINGS_TARGET — the contract', () => {
  it('covers every declared section', () => {
    expect(() => assertSettingsTargetCompleteness()).not.toThrow();
    expect(Object.keys(SECTION_SETTINGS_TARGET).sort()).toEqual([...BRIEFING_SECTION_NAMES].sort());
  });

  it('only points at settings sections that really exist', () => {
    // A typo here would produce a link to a section the settings page cannot
    // resolve — it would silently land the user at the top of the page.
    for (const target of Object.values(SECTION_SETTINGS_TARGET)) {
      if (target) expect(SETTINGS_SECTIONS).toHaveProperty(target);
    }
  });

  it('pins the two cards that can never report a missing configuration', () => {
    // `reminders` and `for_you` read local tables and never raise
    // ConnectorNotConfiguredError (fetchers.py). If that ever changes, this
    // test is where the contract breaks first.
    expect(SECTION_SETTINGS_TARGET.reminders).toBeNull();
    expect(SECTION_SETTINGS_TARGET.for_you).toBeNull();
  });

  it('never sends the person to configure what only the instance decides', () => {
    // The workboard is `not_configured` only when an operator switched it off
    // (ADR-280): there is no setting the person could change.
    expect(SECTION_SETTINGS_TARGET.workboard).toBeNull();
    expect(INSTANCE_GATED_SECTIONS.has('workboard')).toBe(true);
  });

  it('gives every other card a destination', () => {
    const configurable = BRIEFING_SECTION_NAMES.filter(
      section =>
        section !== 'reminders' && section !== 'for_you' && !INSTANCE_GATED_SECTIONS.has(section)
    );
    for (const section of configurable) {
      expect(
        SECTION_SETTINGS_TARGET[section],
        `${section} has nowhere to send the user`
      ).not.toBeNull();
    }
  });
});
