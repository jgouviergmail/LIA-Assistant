/**
 * The « which of these? » card (ADR-367) speaks every interface language (native semantics
 * lot 7): its region, its group of options and its declining answers are named from the
 * locale, and the message a choice sends names the position in that language — never the
 * option's label, which quotes a third party. Rendered with the real catalogues, not the
 * identity translator of `HitlActionCard.test.tsx`.
 */

import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createInstance } from 'i18next';

import de from '../../../../locales/de/translation.json';
import en from '../../../../locales/en/translation.json';
import es from '../../../../locales/es/translation.json';
import fr from '../../../../locales/fr/translation.json';
import it_ from '../../../../locales/it/translation.json';
import zh from '../../../../locales/zh/translation.json';
import { HitlActionCard } from '@/components/chat/HitlActionCard';
import type { HitlCardState } from '@/types/hitl';

const CATALOGUES = [
  ['en', en],
  ['fr', fr],
  ['de', de],
  ['es', es],
  ['it', it_],
  ['zh', zh],
] as const;

const language = createInstance();
await language.init({
  lng: 'en',
  resources: Object.fromEntries(
    CATALOGUES.map(([lng, catalogue]) => [lng, { translation: catalogue }])
  ),
});
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const CHOICE: HitlCardState = {
  status: 'awaiting',
  resolution: null,
  submittedAction: null,
  payload: {
    messageId: 'hitl_choice',
    kind: 'entity_disambiguation',
    actions: [
      { action: 'none', label: 'none', style: 'secondary' },
      { action: 'cancel', label: 'cancel', style: 'destructive' },
    ],
    options: [
      { index: 1, label: 'Marc · Photos · mardi' },
      { index: 2, label: 'Marc · Facture · lundi' },
    ],
  },
};

describe('HitlActionCard — « which of these? » in every language', () => {
  it.each(CATALOGUES)('names itself and its choice in %s', async (lng, catalogue) => {
    await language.changeLanguage(lng);
    const strings = catalogue.chat.hitl;
    const onAction = vi.fn();
    render(<HitlActionCard hitl={CHOICE} onAction={onAction} />);

    expect(
      screen.getByRole('region', { name: strings.title.entity_disambiguation })
    ).toBeInTheDocument();
    const group = screen.getByRole('group', { name: strings.choice.options });
    expect(screen.getByRole('button', { name: strings.actions.none })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: strings.actions.cancel })).toBeInTheDocument();

    await userEvent.click(within(group).getByRole('button', { name: /^2\. Marc · Facture/ }));

    expect(onAction).toHaveBeenCalledWith(
      'select',
      strings.choice.chosen.replace('{{index}}', '2'),
      undefined,
      2
    );
  });
});
