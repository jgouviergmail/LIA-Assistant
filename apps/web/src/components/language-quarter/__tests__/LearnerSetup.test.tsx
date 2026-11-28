import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/lib/api-client';
import type { LanguageCatalog, LanguageLearner } from '@/types/language';
import { LanguageSwitcher } from '../LanguageSwitcher';
import { LearnerSetup } from '../LearnerSetup';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { exists: (key: string) => key.endsWith('language_learner_revision_conflict') },
  }),
}));
afterEach(cleanup);

const CATALOG: LanguageCatalog = {
  languages: ['fr', 'en', 'es', 'de', 'it', 'zh-CN'],
  levels: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  variants: {
    fr: ['fr-FR', 'fr-CA'],
    en: ['en-GB', 'en-US'],
    es: ['es-ES', 'es-MX'],
    de: ['de-DE'],
    it: ['it-IT'],
    'zh-CN': ['zh-CN'],
  },
  venues: [],
  residents: [],
};

function learner(overrides: Partial<LanguageLearner> = {}): LanguageLearner {
  return {
    language: 'it',
    level: 'B1',
    explanation_language: 'fr',
    variant: 'it-IT',
    goals: 'Partir à Bologne',
    revision: 4,
    created_at: '2026-11-19T10:00:00Z',
    practised_at: null,
    ...overrides,
  };
}

describe('a learner profile', () => {
  it('starts on a language other than the interface one, with its variants, explained in it', async () => {
    const onSave = vi.fn().mockResolvedValue(true);
    render(
      <LearnerSetup
        lng="fr"
        catalog={CATALOG}
        learners={[]}
        goalsChars={600}
        busy={false}
        onSave={onSave}
      />
    );

    const language = screen.getByRole('combobox', { name: 'languageQuarter.learner.practise' });
    expect(language).toHaveValue('en');
    expect(screen.getByRole('combobox', { name: 'languageQuarter.learner.variant' })).toHaveValue(
      'en-GB'
    );
    expect(
      screen.getByRole('combobox', { name: 'languageQuarter.learner.explanation' })
    ).toHaveValue('fr');
    fireEvent.click(screen.getByRole('radio', { name: /^B2/ }));
    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.learner.goals' }), {
      target: { value: '  Travailler à Londres  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.learner.start' }));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith('en', {
        level: 'B2',
        explanation_language: 'fr',
        variant: 'en-GB',
        goals: 'Travailler à Londres',
        revision: null,
      })
    );
  });

  it('offers no variant choice for a language that has one, and resets it with the language', async () => {
    const onSave = vi.fn().mockResolvedValue(true);
    render(
      <LearnerSetup
        lng="en"
        catalog={CATALOG}
        learners={[]}
        goalsChars={600}
        busy={false}
        onSave={onSave}
      />
    );

    fireEvent.change(screen.getByRole('combobox', { name: 'languageQuarter.learner.practise' }), {
      target: { value: 'de' },
    });

    expect(screen.queryByRole('combobox', { name: 'languageQuarter.learner.variant' })).toBeNull();
    fireEvent.change(screen.getByRole('combobox', { name: 'languageQuarter.learner.practise' }), {
      target: { value: 'es' },
    });
    expect(screen.getByRole('combobox', { name: 'languageQuarter.learner.variant' })).toHaveValue(
      'es-ES'
    );
    // A select shows its first option for a value it does not hold: what is SENT is the proof.
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.learner.start' }));
    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith('es', expect.objectContaining({ variant: 'es-ES' }))
    );
  });

  it('never offers a language already learned', () => {
    render(
      <LearnerSetup
        lng="fr"
        catalog={CATALOG}
        learners={[learner()]}
        goalsChars={600}
        busy={false}
        onSave={vi.fn()}
      />
    );

    const italian = within(
      screen.getByRole('combobox', { name: 'languageQuarter.learner.practise' })
    ).getByRole('option', { name: /Italiano/ });
    expect(italian).toBeDisabled();
  });

  it('changes a profile at the revision it was read, and removes it only once confirmed', async () => {
    const onSave = vi.fn().mockResolvedValue(true);
    const onRemove = vi.fn().mockResolvedValue(undefined);
    const current = learner();
    render(
      <LearnerSetup
        lng="fr"
        catalog={CATALOG}
        learners={[current]}
        editing={current}
        goalsChars={600}
        busy={false}
        onSave={onSave}
        onRemove={onRemove}
        onCancel={vi.fn()}
      />
    );

    expect(screen.queryByRole('combobox', { name: 'languageQuarter.learner.practise' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.learner.save' }));
    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        'it',
        expect.objectContaining({ level: 'B1', revision: 4 })
      )
    );

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.learner.remove' }));
    fireEvent.keyDown(await screen.findByRole('alertdialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(onRemove).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.learner.remove' }));
    const dialog = await screen.findByRole('alertdialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'languageQuarter.learner.remove' }));
    await waitFor(() => expect(onRemove).toHaveBeenCalledWith(current));
  });
});

describe('a refused profile change', () => {
  it('is said with the reason the store gave', () => {
    const current = learner();
    render(
      <LearnerSetup
        lng="fr"
        catalog={CATALOG}
        learners={[current]}
        editing={current}
        goalsChars={600}
        busy={false}
        refusal={
          new ApiError('conflict', 409, {
            detail: { error_code: 'language_learner_revision_conflict' },
          })
        }
        onSave={vi.fn()}
      />
    );

    expect(screen.getByRole('alert')).toHaveTextContent(
      'languageQuarter.errors.language_learner_revision_conflict'
    );
  });

  it('says nothing while nothing was refused', () => {
    render(
      <LearnerSetup
        lng="fr"
        catalog={CATALOG}
        learners={[]}
        goalsChars={600}
        busy={false}
        onSave={vi.fn()}
      />
    );

    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('the language switcher', () => {
  it('presses the language shown and switches on a click', () => {
    const onSelect = vi.fn();
    render(
      <LanguageSwitcher
        lng="fr"
        learners={[learner(), learner({ language: 'es', level: 'A2', variant: 'es-MX' })]}
        current="it"
        canAdd
        onSelect={onSelect}
        onAdd={vi.fn()}
        onSettings={vi.fn()}
      />
    );

    const group = screen.getByRole('group', { name: 'languageQuarter.languages.label' });
    const italian = within(group).getByRole('button', { name: 'languageQuarter.names.it · B1' });
    expect(italian).toHaveAttribute('aria-pressed', 'true');
    const spanish = within(group).getByRole('button', { name: 'languageQuarter.names.es · A2' });
    expect(spanish).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(spanish);
    expect(onSelect).toHaveBeenCalledWith('es');
    expect(
      screen.getByRole('button', { name: 'languageQuarter.languages.add' })
    ).toBeInTheDocument();
  });

  it('shows the flag and the level, the language said in words to the ear and on hover', () => {
    render(
      <LanguageSwitcher
        lng="fr"
        learners={[learner({ language: 'zh-CN', level: 'A1', variant: 'zh-CN' })]}
        current="zh-CN"
        canAdd={false}
        onSelect={vi.fn()}
        onAdd={vi.fn()}
        onSettings={vi.fn()}
      />
    );

    const chip = screen.getByRole('button', { name: 'languageQuarter.names.zh-CN · A1' });
    expect(chip).toHaveTextContent(/^A1$/);
    expect(chip).toHaveAttribute('title', 'languageQuarter.names.zh-CN · A1');
    // The flag is the picture of the language, decorative: the name says it.
    const flag = chip.querySelector('img');
    expect(flag).toHaveAttribute('alt', '');
    expect(flag?.getAttribute('src')).toContain('cn.svg');
  });
});
