/**
 * The « where it runs » section in the person's real words (ADR-378 amendment
 * 2026-12-18): the global stub's `t` echoes keys, which hides what a string
 * interpolates — this file reads the French catalogue itself.
 */
import { describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { ConversationCatalogueConfig, ConversationSummary } from '@/types/conversation';
import fr from '../../../../locales/fr/translation.json';
import { RoutineDiscussionField } from '../RoutineDiscussionField';

const language = createInstance();
await language.init({ lng: 'fr', resources: { fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const RULES: ConversationCatalogueConfig = {
  creation_enabled: true,
  background_runs_enabled: true,
  title_max_length: 40,
  title_pattern: '^[^\\u0000]*$',
  offset_max: 1000,
  page_default_limit: 30,
  page_max_limit: 100,
};

function annex(id: string, title: string): ConversationSummary {
  return {
    id,
    user_id: 'u',
    kind: 'secondary',
    revision: 0,
    title,
    message_count: 0,
    total_tokens: 0,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-18T10:00:00Z',
  };
}

describe('RoutineDiscussionField, in French', () => {
  it('says how many discussions the list holds when the account has more', () => {
    renderWithProviders(
      <RoutineDiscussionField
        idPrefix="sa"
        value={{ kind: 'main' }}
        onChange={vi.fn()}
        discussions={[annex('d1', 'Veille'), annex('d2', 'Projet'), annex('d3', 'Voyage')]}
        loading={false}
        unavailable={false}
        truncated
        rules={RULES}
        problem={null}
      />
    );

    expect(
      screen.getByText(
        'Seules tes 3 discussions les plus récentes sont listées : pour une autre, choisis « Nouvelle discussion… » et tape son nom exact.'
      )
    ).toBeVisible();
  });
});
