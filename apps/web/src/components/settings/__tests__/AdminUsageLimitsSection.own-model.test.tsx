/**
 * AdminUsageLimitsSection — what an account's own model took of its cycle (spec 2026-12-22).
 *
 * The line exists for an account a model lives in and for no other, says a figure of zero as
 * one, and writes the figures in the reader's language. The sentences are the real ones: only
 * the API client is replaced.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { makeUsageLimitsUser } from '@/__tests__/factories';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { Language } from '@/i18n/settings';
import type { AdminUserUsageLimitResponse } from '@/types/usage-limits';

const language = createInstance();
await language.init({
  lng: 'fr',
  resources: { fr: { translation: fr }, en: { translation: en } },
});
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  apiClient: { get, put: vi.fn() },
}));
vi.mock('@/components/settings/AdminInstanceBudgetCard', () => ({
  AdminInstanceBudgetCard: () => null,
}));

import { AdminUsageLimitsSection } from '../AdminUsageLimitsSection';

/** One account's line of the table. */
async function lineOf(email: string): Promise<HTMLElement> {
  const line = (await screen.findByText(email)).closest('tr');
  if (line === null) throw new Error(`no line holds ${email}`);
  return line;
}

/** Own-model sentences of one account's line. */
async function ownModelLines(email: string): Promise<string[]> {
  const line = await lineOf(email);
  const opening = fr.usage_limits.table.own_model.split('{{share}}')[0];
  return within(line)
    .queryAllByText(text => text.startsWith(opening))
    .map(node => node.textContent ?? '');
}

function serve(lng: Language, ...users: AdminUserUsageLimitResponse[]) {
  get.mockResolvedValue({
    users,
    total: users.length,
    page: 1,
    page_size: 20,
    total_pages: 1,
  });
  renderWithProviders(<AdminUsageLimitsSection lng={lng} />);
}

const sentence = (share: string) => language.t('usage_limits.table.own_model', { share });

beforeEach(async () => {
  vi.clearAllMocks();
  await language.changeLanguage('fr');
});

describe('AdminUsageLimitsSection — the part its own model took', () => {
  it('is said in tokens and in euros for an account a model lives in, and for no other', async () => {
    serve(
      'fr',
      makeUsageLimitsUser({
        user_id: 'u1',
        email: 'ada@example.com',
        own_model_cycle_tokens: 1_234_567,
        own_model_cycle_cost: '0.800000',
      }),
      makeUsageLimitsUser({ user_id: 'u2', email: 'bob@example.com' })
    );
    expect(await ownModelLines('ada@example.com')).toEqual([sentence('1,2 M'), sentence('0,80 €')]);
    expect(await ownModelLines('bob@example.com')).toEqual([]);
  });

  it('is said of an account with no limit too, and of a model that spent nothing yet', async () => {
    serve(
      'fr',
      makeUsageLimitsUser({
        email: 'ada@example.com',
        token_limit_per_cycle: null,
        cost_limit_per_cycle: null,
        own_model_cycle_tokens: 0,
        own_model_cycle_cost: '0',
      })
    );
    expect(await ownModelLines('ada@example.com')).toEqual([sentence('0'), sentence('0,00 €')]);
  });

  it('is written like the amounts beside it, all in the language of the reader', async () => {
    await language.changeLanguage('en');
    serve(
      'en',
      makeUsageLimitsUser({
        email: 'ada@example.com',
        cycle_cost: 1.2,
        cost_limit_per_cycle: 5,
        total_cost: 3.4,
        cost_limit_absolute: 50,
        own_model_cycle_tokens: 0,
        own_model_cycle_cost: '0.800000',
      })
    );
    const line = await lineOf('ada@example.com');
    expect(line).toHaveTextContent('€1.20/€5.00');
    expect(line).toHaveTextContent('€3.40/€50.00');
    expect(line).toHaveTextContent(sentence('€0.80'));
  });
});
