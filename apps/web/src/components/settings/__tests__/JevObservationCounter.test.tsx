/**
 * A provisional observation's counter on the JEV screen (owner decision 2026-12-18).
 *
 * Under a provisional observation (the passage reranking's, the memory selection's),
 * the row says in words where it stands: nothing observed yet, the days and the
 * observations so far, or « OK » once enough was observed to decide. The sentence names
 * no unit of its own — a search for one usage is a turn for another. Read through the
 * REAL English and French resources: a key losing a placeholder, or a language losing
 * the sentence, fails here. A usage that declares no window shows no counter.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { JevObservationWindow, JevUsageStatus } from '@/types/jev';

const language = vi.hoisted(() => ({ value: 'en' as 'en' | 'fr' }));
const { translate } = vi.hoisted(() => {
  /* eslint-disable @typescript-eslint/no-require-imports -- vi.hoisted runs before ESM imports resolve */
  const resources = {
    en: require('../../../../locales/en/translation.json') as Record<string, unknown>,
    fr: require('../../../../locales/fr/translation.json') as Record<string, unknown>,
  };
  /* eslint-enable @typescript-eslint/no-require-imports */
  const lookup = (key: string): string => {
    const value = key.split('.').reduce<unknown>((node, part) => {
      if (node && typeof node === 'object' && part in node) {
        return (node as Record<string, unknown>)[part];
      }
      return undefined;
    }, resources[language.value]);
    return typeof value === 'string' ? value : key;
  };
  return {
    translate: (key: string, params?: Record<string, unknown>) =>
      lookup(key).replace(/\{\{(\w+)\}\}/g, (_m, name: string) => String(params?.[name] ?? '')),
  };
});

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: translate,
    i18n: { language: language.value, changeLanguage: vi.fn() },
  }),
}));

import { JevUsageRow } from '../JevUsageRow';

function observation(standing: JevObservationWindow | null): JevUsageStatus {
  return {
    usage: 'passage_rerank_observation',
    label_key: 'settings.admin.jev.usages.passage_rerank_observation',
    llm_type: 'jev_passage_rerank',
    enabled: true,
    effective: true,
    readiness: 'ready',
    observes: true,
    gates: [],
    qualified: true,
    observation_window: standing,
  };
}

function render(item: JevUsageStatus) {
  return renderWithProviders(
    <JevUsageRow
      lng={language.value}
      item={item}
      busy={false}
      days={30}
      statistics={undefined}
      statisticsPending={false}
      onToggle={vi.fn()}
      onMoveThresholds={vi.fn()}
    />
  );
}

const NONE = {
  first_day: null,
  days: 0,
  required_days: 7,
  operations: 0,
  required_operations: 120,
  ready: false,
};

beforeEach(() => {
  language.value = 'en';
});

describe('the observation counter', () => {
  it.each([
    ['en', 'Observation: nothing observed yet'],
    ['fr', 'Observation : rien d’observé pour l’instant'],
  ] as const)('says nothing was observed yet in %s', (locale, said) => {
    language.value = locale;
    render(observation(NONE));
    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it.each([
    ['en', 'Observation: day 3 of 7 · 54 observations of 120'],
    ['fr', 'Observation : jour 3 sur 7 · 54 observations sur 120'],
  ] as const)('says the days and the observations so far in %s', (locale, said) => {
    language.value = locale;
    render(
      observation({ ...NONE, first_day: '2026-12-19', days: 3, operations: 54, ready: false })
    );
    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it.each([
    ['en', 'OK: enough observed to decide'],
    ['fr', 'OK : assez observé pour décider'],
  ] as const)('says « OK » once enough was observed, in %s', (locale, said) => {
    language.value = locale;
    render(observation({ ...NONE, first_day: '2026-12-15', days: 7, operations: 30, ready: true }));
    expect(screen.getByText(said)).toBeInTheDocument();
  });

  it('shows no counter for a usage that declares no window', () => {
    render(observation(null));
    expect(screen.queryByText(/Observation:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/OK:/)).not.toBeInTheDocument();
  });
});
