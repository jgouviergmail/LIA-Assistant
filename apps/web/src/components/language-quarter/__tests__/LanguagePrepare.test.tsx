import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ComponentProps } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { LanguageLearner, NotebookEntry, QuarterView } from '@/types/language';
import type { TheatrePreparationSeed, TrainingWorkspace } from '@/types/training';
import { LanguageDraftProvider } from '../LanguageDraftProvider';
import { LanguagePrepare } from '../LanguagePrepare';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars && 'name' in vars ? `${key}:${String(vars.name)}` : key,
  }),
}));
afterEach(cleanup);

const LEARNER: LanguageLearner = {
  language: 'it',
  level: 'A2',
  explanation_language: 'fr',
  variant: 'it-IT',
  goals: 'Bologne',
  revision: 1,
  created_at: '2026-11-19T10:00:00Z',
  practised_at: null,
};

const QUARTER: QuarterView = {
  language: 'it',
  venues: [
    {
      id: 'cafe',
      sign: 'Bar Centrale',
      keeper: { id: 'keeper.cafe', name: 'Giulia', greeting: 'Ciao!' },
    },
  ],
  residents: [{ id: 'resident.painter', name: 'Marco', greeting: 'Salve!', role: 'painter' }],
};

const LIVE: TrainingWorkspace['live'] = {
  available: false,
  provider: null,
  model: null,
  transport: 'websocket',
  reason: 'training_live_connector_missing',
  payer: 'personal_connector',
};

function entry(id: string): NotebookEntry {
  return {
    id,
    language: 'it',
    kind: 'word',
    term: `parola ${id}`,
    gloss: `mot ${id}`,
    example: '',
    note: '',
    origin: 'debrief',
    source_attempt_id: null,
    status: 'learning',
    due_at: '2026-11-19T10:00:00Z',
    last_review_at: null,
    reps: 1,
    lapses: 0,
    revision: 1,
    created_at: '2026-11-18T10:00:00Z',
  };
}

type Props = ComponentProps<typeof LanguagePrepare>;

function props(overrides: Partial<Props> = {}): Props {
  return {
    lng: 'fr',
    learner: LEARNER,
    quarter: QUARTER,
    choice: {
      activity: 'situation',
      venue: 'cafe',
      situation: { id: 'order_coffee', theme: 'food', level: 'A1' },
    },
    reviewEntries: [],
    bounds: {
      title_chars: 120,
      goal_chars: 400,
      context_chars: 4000,
      review_targets: 3,
      language_focus_chars: 200,
    },
    live: LIVE,
    canCreate: true,
    busy: false,
    from: null,
    editing: null,
    onPrepare: vi.fn().mockResolvedValue(true),
    onCancel: vi.fn(),
    ...overrides,
  };
}

/** The preparation inside a provider that outlives it, as the dashboard layout keeps it. */
function stage(initial: Props) {
  const view = render(
    <LanguageDraftProvider>
      <LanguagePrepare {...initial} />
    </LanguageDraftProvider>
  );
  return {
    show: (next: Props) =>
      view.rerender(
        <LanguageDraftProvider>
          <LanguagePrepare key={String(Math.random())} {...next} />
        </LanguageDraftProvider>
      ),
    leave: () =>
      view.rerender(
        <LanguageDraftProvider>
          <p>away</p>
        </LanguageDraftProvider>
      ),
  };
}

function sent(onPrepare: Props['onPrepare']): TheatrePreparationSeed {
  const call = vi.mocked(onPrepare).mock.calls[0];
  if (!call) throw new Error('nothing was prepared');
  return call[0];
}

describe('preparing a situation', () => {
  it('freezes the person own settings in the profile, in writing by default', async () => {
    const initial = props();
    stage(initial);

    fireEvent.change(screen.getByRole('combobox', { name: 'languageQuarter.prepare.level' }), {
      target: { value: 'B2' },
    });
    fireEvent.change(screen.getByRole('combobox', { name: 'languageQuarter.prepare.opener' }), {
      target: { value: 'actor' },
    });
    fireEvent.click(screen.getByRole('radio', { name: /languageQuarter\.prepare\.inline/ }));
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    const seed = sent(initial.onPrepare);
    expect(seed.modality).toBe('written');
    expect(seed.preparation.opener).toBe('actor');
    expect(seed.preparation.title).toBe('languageQuarter.situations.order_coffee.title');
    expect(seed.preparation.immersion).toEqual(
      expect.objectContaining({
        language: 'it',
        variant: 'it-IT',
        activity: 'situation',
        situation: 'order_coffee',
        level: 'B2',
        corrections: 'inline',
        goals: 'Bologne',
      })
    );
  });

  it('presents the situation: its place, its theme, how its level fits, what the card holds', () => {
    stage(props());

    const about = screen.getByRole('region', { name: 'languageQuarter.prepare.aboutTitle' });
    expect(about).toHaveTextContent('languageQuarter.venues.cafe');
    expect(about).toHaveTextContent('languageQuarter.themes.food');
    expect(about).toHaveTextContent('A1 · languageQuarter.catalogue.fit.below');
    expect(about).toHaveTextContent('languageQuarter.prepare.cardHint');
  });

  it('offers a spoken session only with a voice connection, saying why not', () => {
    stage(props());

    const modality = screen.getByRole('combobox', { name: 'languageQuarter.prepare.modality' });
    expect(
      within(modality).getByRole('option', { name: 'languageQuarter.prepare.live' })
    ).toBeDisabled();
    expect(modality).toHaveAccessibleDescription(expect.stringContaining('theatre.live'));
  });

  it('creates nothing while one creation is already on its way, whatever submits the form', () => {
    const initial = props({ busy: true });
    stage(initial);
    const create = screen.getByRole('button', { name: 'languageQuarter.prepare.create' });

    // Enter in a field submits without the button: the handler refuses, not the DOM.
    const form = create.closest('form');
    if (!form) throw new Error('the creation button sits in no form');
    fireEvent.submit(form);

    expect(initial.onPrepare).not.toHaveBeenCalled();
  });
});

describe('a situation of the person own', () => {
  const custom = props({ choice: { activity: 'custom' } });

  function type(setting: string, objective: string) {
    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' }), {
      target: { value: setting },
    });
    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.prepare.objective' }), {
      target: { value: objective },
    });
  }

  it('titles the session by its objective within its bound, its scene as the line under it', async () => {
    const own = props({ choice: { activity: 'custom' } });
    stage(own);
    const objective = 'Comprare formaggio e chiedere consiglio al venditore '.repeat(6).trim();
    type('Al mercato', objective);
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(own.onPrepare).toHaveBeenCalledOnce());
    const { title, goal } = sent(own.onPrepare).preparation;
    expect(Array.from(title).length).toBeLessThanOrEqual(120);
    expect(title.endsWith('…')).toBe(true);
    expect(objective.startsWith(title.slice(0, -1))).toBe(true);
    expect(goal).toBe('Al mercato');
  });

  it('keeps what was typed when the person leaves the form and comes back', () => {
    const view = stage(custom);
    type('Al mercato di Bologna', 'Comprare formaggio');

    view.leave();
    view.show(custom);

    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
      'Al mercato di Bologna'
    );
    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.objective' })).toHaveValue(
      'Comprare formaggio'
    );
  });

  it('forgets it once the session exists, and keeps it when the creation was refused', async () => {
    const refused = { ...custom, onPrepare: vi.fn().mockResolvedValue(false) };
    const view = stage(refused);
    type('  Al mercato\n', ' Comprare ');
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));
    await waitFor(() => expect(refused.onPrepare).toHaveBeenCalledOnce());

    view.show(custom);
    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
      '  Al mercato\n'
    );
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));
    await waitFor(() => expect(custom.onPrepare).toHaveBeenCalledOnce());
    expect(sent(custom.onPrepare).preparation.immersion?.custom).toEqual({
      setting: 'Al mercato',
      objective: 'Comprare',
    });

    view.show(custom);
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
        ''
      )
    );
  });

  it('never brings one language situation into another', () => {
    const view = stage(custom);
    type('Al mercato', 'Comprare');

    view.show({ ...custom, learner: { ...LEARNER, language: 'es', variant: 'es-ES' } });

    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
      ''
    );
  });
});

describe('an encounter in the quarter', () => {
  it('names each character by what they do, and leaves the opening to the person', async () => {
    const initial = props({ choice: { activity: 'encounter' } });
    stage(initial);

    const who = screen.getByRole('combobox', { name: 'languageQuarter.prepare.character' });
    expect(
      within(who).getByRole('option', { name: 'Giulia — languageQuarter.venues.cafe' })
    ).toBeInTheDocument();
    fireEvent.change(who, { target: { value: 'resident.painter' } });
    expect(screen.queryByRole('combobox', { name: 'languageQuarter.prepare.opener' })).toBeNull();
    expect(
      within(who).getByRole('option', { name: 'Marco — languageQuarter.residents.painter' })
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    const seed = sent(initial.onPrepare);
    expect(seed.preparation.opener).toBe('person');
    expect(seed.preparation.immersion?.npc).toBe('resident.painter');
  });

  it('starts with the character the person came to talk to, in the World or at its door', async () => {
    const initial = props({ choice: { activity: 'encounter', npc: 'resident.painter' } });
    stage(initial);

    const who = screen.getByRole('combobox', { name: 'languageQuarter.prepare.character' });
    expect(who).toHaveValue('resident.painter');
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));
    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    expect(sent(initial.onPrepare).preparation.immersion?.npc).toBe('resident.painter');
  });

  it('sends no character its list does not show yet, and keeps the one asked for once read', async () => {
    // Met in the World before the quarter's cast is read: the list is empty, so nothing is named.
    const initial = props({
      choice: { activity: 'encounter', npc: 'resident.painter' },
      quarter: undefined,
    });
    const view = render(
      <LanguageDraftProvider>
        <LanguagePrepare {...initial} />
      </LanguageDraftProvider>
    );
    const create = screen.getByRole('button', { name: 'languageQuarter.prepare.create' });
    expect(create).toBeDisabled();

    view.rerender(
      <LanguageDraftProvider>
        <LanguagePrepare {...initial} quarter={QUARTER} />
      </LanguageDraftProvider>
    );
    expect(screen.getByRole('combobox', { name: 'languageQuarter.prepare.character' })).toHaveValue(
      'resident.painter'
    );
    fireEvent.click(create);
    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    expect(sent(initial.onPrepare).preparation.immersion?.npc).toBe('resident.painter');
  });

  it('promises no card, since the character opens on a greeting', () => {
    stage(props({ choice: { activity: 'encounter' } }));

    expect(screen.getByText('languageQuarter.prepare.freeEncounter')).toBeInTheDocument();
    expect(screen.queryByText('languageQuarter.prepare.free')).toBeNull();
  });
});

describe('an exercise set', () => {
  it('works on what the person names, in writing, with the due words unless left out', async () => {
    const initial = props({
      choice: { activity: 'drill' },
      reviewEntries: ['1', '2'].map(entry),
    });
    stage(initial);

    expect(screen.queryByRole('combobox', { name: 'languageQuarter.prepare.modality' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'languageQuarter.prepare.opener' })).toBeNull();
    expect(screen.queryByRole('radio', { name: /languageQuarter\.prepare\.inline/ })).toBeNull();
    const focus = screen.getByRole('textbox', { name: 'languageQuarter.prepare.focus' });
    expect(focus).toHaveAttribute('maxLength', '200');
    fireEvent.change(focus, { target: { value: '  il passato prossimo ' } });
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    const seed = sent(initial.onPrepare);
    expect(seed.modality).toBe('written');
    expect(seed.preparation.immersion).toEqual(
      expect.objectContaining({
        activity: 'drill',
        focus: 'il passato prossimo',
        review_targets: [
          { entry_id: '1', term: 'parola 1', gloss: 'mot 1' },
          { entry_id: '2', term: 'parola 2', gloss: 'mot 2' },
        ],
      })
    );
  });

  it('promises the exercises next, and says how the set goes rather than its focus twice', async () => {
    const initial = props({ choice: { activity: 'drill' } });
    stage(initial);

    expect(screen.getByText('languageQuarter.prepare.freeDrill')).toBeInTheDocument();
    expect(screen.queryByText('languageQuarter.prepare.free')).toBeNull();
    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.prepare.focus' }), {
      target: { value: 'gli articoli' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    expect(sent(initial.onPrepare).preparation.goal).toBe('languageQuarter.prepare.drillGoal');
  });

  it('leaves the due words out when the person says so', async () => {
    const initial = props({ choice: { activity: 'drill' }, reviewEntries: ['1'].map(entry) });
    stage(initial);

    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.prepare.focus' }), {
      target: { value: 'gli articoli' },
    });
    fireEvent.click(screen.getByRole('checkbox', { name: /languageQuarter\.prepare\.withDue/ }));
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    expect(sent(initial.onPrepare).preparation.immersion?.review_targets).toEqual([]);
  });
});

describe('a review conversation', () => {
  it('brings back at most the bound the workspace publishes', async () => {
    const initial = props({
      choice: { activity: 'review' },
      reviewEntries: ['1', '2', '3', '4', '5'].map(entry),
    });
    stage(initial);

    expect(screen.getByText('parola 3')).toHaveAttribute('lang', 'it');
    expect(screen.queryByText('parola 4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));

    await waitFor(() => expect(initial.onPrepare).toHaveBeenCalledOnce());
    expect(sent(initial.onPrepare).preparation.immersion?.review_targets).toEqual([
      { entry_id: '1', term: 'parola 1', gloss: 'mot 1' },
      { entry_id: '2', term: 'parola 2', gloss: 'mot 2' },
      { entry_id: '3', term: 'parola 3', gloss: 'mot 3' },
    ]);
  });
});

describe('a form opened on a session', () => {
  const from: NonNullable<Props['from']> = {
    level: 'B2',
    corrections: 'inline',
    modality: 'written',
    opener: 'actor',
    custom: { setting: 'Un texte collé : une lettre entière.', objective: 'Répondre à la lettre' },
    npc: null,
    focus: '',
    targets: [],
  };
  const own = props({ choice: { activity: 'custom' }, from });

  it('starts from the session settings, sends them, and says it copies a session', async () => {
    stage(own);
    expect(screen.getByRole('status')).toHaveTextContent('languageQuarter.prepare.copied');
    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
      from.custom?.setting
    );
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));
    await waitFor(() => expect(own.onPrepare).toHaveBeenCalledOnce());
    const seed = sent(own.onPrepare);
    expect(seed.preparation.immersion).toMatchObject({
      level: 'B2',
      corrections: 'inline',
      custom: from.custom,
    });
    expect(seed.preparation.opener).toBe('actor');
  });

  it('keeps the session words to itself: the next new situation starts empty', () => {
    const view = stage(own);
    fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' }), {
      target: { value: 'Changé ici' },
    });
    view.leave();
    view.show(props({ choice: { activity: 'custom' } }));
    expect(screen.getByRole('textbox', { name: 'languageQuarter.prepare.setting' })).toHaveValue(
      ''
    );
  });

  it('edits the session: it says so, saves, and warns a paid card may be written again', async () => {
    const editing = props({
      ...own,
      editing: { prepared: true },
      onPrepare: vi.fn().mockResolvedValue(true),
    });
    stage(editing);
    expect(screen.getByRole('status')).toHaveTextContent('languageQuarter.prepare.editingPrepared');
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.save' }));
    await waitFor(() => expect(editing.onPrepare).toHaveBeenCalledOnce());
    expect(sent(editing.onPrepare).modality).toBe('written');
  });

  it('a copied review brings back the original words, not the words due now', async () => {
    const words = [{ entry_id: 'e9', term: 'il binario', gloss: 'le quai' }];
    const review = props({
      choice: { activity: 'review' },
      reviewEntries: [entry('due-now')],
      from: { ...from, custom: null, targets: words },
    });
    stage(review);
    expect(screen.getByText('il binario')).toBeInTheDocument();
    expect(screen.queryByText('parola due-now')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.prepare.create' }));
    await waitFor(() => expect(review.onPrepare).toHaveBeenCalledOnce());
    expect(sent(review.onPrepare).preparation.immersion?.review_targets).toEqual(words);
  });
});
