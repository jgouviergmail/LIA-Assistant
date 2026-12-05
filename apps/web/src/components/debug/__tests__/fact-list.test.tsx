import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import type { ReactElement } from 'react';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { FactList } from '../FactList';
import type { FactRecord } from '../facts';

vi.mock('react-i18next', async original => await original<typeof import('react-i18next')>());
const i18n = createInstance();
beforeAll(async () => {
  await i18n.init({
    lng: 'en',
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
});

function show(facts: FactRecord, language = 'en'): ReturnType<typeof render> {
  void i18n.changeLanguage(language);
  const element: ReactElement = (
    <I18nextProvider i18n={i18n}>
      <FactList facts={facts} />
    </I18nextProvider>
  );
  return render(element);
}

function definitionOf(label: string): HTMLElement {
  const term = screen.getByText(label, { selector: 'dt' });
  const row = term.parentElement;
  if (!row) throw new Error('A term stands in a row');
  return within(row).getByRole('definition');
}

/** The value of a field nobody labelled: its term is the key itself, in code type. */
function definitionOfKey(name: string): HTMLElement {
  const row = screen.getByText(name, { selector: 'dt > code' }).parentElement?.parentElement;
  if (!row) throw new Error('A term stands in a row');
  return within(row).getByRole('definition');
}

describe('a fact sheet reads each short value on its label’s line', () => {
  it.each([
    ['en', 'Input tokens', '95,007', 'Model', 'No value'],
    ['fr', 'Tokens d’entrée', '95 007', 'Modèle', 'Aucune valeur'],
  ])('pairs every label with its value (%s)', (language, tokens, count, model, none) => {
    show({ tokens_in: 95007, model_name: 'gpt-x.1', settled: true, parent_id: null }, language);
    expect(definitionOf(tokens)).toHaveTextContent(count);
    expect(definitionOf(model)).toHaveTextContent('gpt-x.1');
    // A real null is no loss: it reads « — », never « not captured ».
    const empty = definitionOf(i18n.t('chat.debug_panel.observation.fields.parent_id'));
    expect(empty).toHaveTextContent('—');
    expect(empty).toHaveTextContent(none);
    expect(screen.queryByText(i18n.t('chat.debug_panel.observation.unknown'))).toBeNull();
  });

  it('writes durations, costs and instants in the app’s language and zone', () => {
    show({ latency_ms: 1250, cost_eur: '0.002', created_at: '2026-12-04T21:00:00+00:00' }, 'fr');
    expect(definitionOf('Latence')).toHaveTextContent('1,25 s');
    expect(definitionOf('Coût (EUR)')).toHaveTextContent('0,002000 €');
    const instant = within(definitionOf('Créé le')).getByText(
      (_, node) => node?.tagName === 'TIME'
    );
    expect(instant).toHaveAttribute('dateTime', '2026-12-04T21:00:00+00:00');
  });
});

describe('every loss is said where it happened', () => {
  it('names a masked, an unreadable and a left-out value', () => {
    show({
      apiKey: { __redacted__: 'credential' },
      code: { __redacted__: 'script' },
      client: { __opaque__: 'Client' },
      deep: { __opaque__: 'depth' },
      __omitted__: 2,
    });
    expect(screen.getByText('Masked: credential')).toBeVisible();
    expect(screen.getByText('Masked: code shown to administrators only')).toBeVisible();
    expect(screen.getByText('Not readable: Client object')).toBeVisible();
    expect(screen.getByText('Not readable: nested too deep')).toBeVisible();
    expect(screen.getByText('2 items not captured')).toBeVisible();
  });

  it('shows a cut text’s two kept ends around one stated gap, as inert text', () => {
    show({
      prompt_context: { __cut__: { head: '<b>BEGIN</b>', tail: 'END', omitted: 316203 } },
    });
    const text = screen.getByRole('region', { name: 'Context for the model' });
    expect(text.textContent).toMatch(/<b>BEGIN<\/b>.*316,203 characters not captured here.*END/s);
    expect(text.querySelector('b')).toBeNull();
  });
});

describe('a model conversation reads as messages', () => {
  const conversation: FactRecord = {
    inputs: [
      [
        { role: 'system', content: 'You are LIA.' },
        { role: 'human', content: 'When is my next appointment?' },
      ],
    ],
    outputs: [
      {
        role: 'ai',
        content: [
          { type: 'reasoning', text: 'The person asks about tomorrow.' },
          { type: 'text', text: 'Tomorrow at 10.' },
        ],
        tool_calls: [{ name: 'search_events_tool', args: { day: 'tomorrow' }, id: 'call-1' }],
        finish_reason: 'max_tokens',
      },
    ],
  };

  it('opens the last message, folds the others unmounted, and states a cut answer', async () => {
    const user = userEvent.setup();
    show(conversation);
    expect(screen.getByRole('region', { name: 'Person' })).toHaveTextContent(
      'When is my next appointment?'
    );
    // Folded, the system message is one line: its first words, its body unmounted.
    expect(screen.queryByRole('region', { name: 'System instructions' })).toBeNull();
    expect(screen.getByText('You are LIA.')).toBeVisible();
    await user.click(screen.getByText('System instructions'));
    expect(screen.getByRole('region', { name: 'System instructions' })).toHaveTextContent(
      'You are LIA.'
    );
    expect(screen.getByText('Answer cut')).toBeVisible();
    expect(screen.getByRole('region', { name: 'Reasoning' })).toHaveTextContent(
      'The person asks about tomorrow.'
    );
    expect(screen.getByText('search_events_tool')).toBeVisible();
    // An argument nobody labelled reads as its own key, never as English invented from it.
    expect(definitionOfKey('day')).toHaveTextContent('tomorrow');
    expect(screen.queryByText('Day')).toBeNull();
  });

  it('says where blocks and calls were left out, never as raw markers', async () => {
    const user = userEvent.setup();
    show({
      outputs: [
        { role: 'tool', content: { __opaque__: 'depth' } },
        {
          role: 'ai',
          content: [{ type: 'text', text: 'Three events.' }, { __omitted__: 3 }],
          tool_calls: [{ name: 'search_events_tool', args: {}, id: 'call-1' }, { __omitted__: 2 }],
        },
      ],
    });
    expect(screen.getByText('Three events.')).toBeVisible();
    expect(screen.getByText('3 items not captured')).toBeVisible();
    expect(screen.getByText('2 items not captured')).toBeVisible();
    // A single call is drawn: the left-out ones are counted, not shown as calls.
    expect(screen.getAllByText('search_events_tool')).toHaveLength(1);
    await user.click(screen.getByText('Tool result'));
    expect(screen.getByText('Not readable: nested too deep')).toBeVisible();
    expect(document.body.textContent).not.toContain('__omitted__');
    expect(document.body.textContent).not.toContain('__opaque__');
  });
});

describe('a nested record folds by its size', () => {
  it('opens a small record and mounts a large one only once opened', async () => {
    const user = userEvent.setup();
    const large = Object.fromEntries(
      Array.from({ length: 13 }, (_, index) => [`field_${index}`, `value ${index}`])
    );
    show({ query_intelligence: { route_to: 'planner' }, registry: large });
    expect(definitionOf('Route selected')).toHaveTextContent('planner');
    expect(screen.queryByText('value 12')).toBeNull();
    await user.click(screen.getByText('Registry', { selector: 'summary span' }));
    expect(screen.getByText('value 12')).toBeVisible();
  });
});

describe('a long text is copied with a spoken confirmation', () => {
  it('says « Copied » for a moment, then offers the copy again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      show({ context: 'A line of context.\n'.repeat(40) });
      // A short text reads alone; this one is long, so it carries its tools.
      await user.click(screen.getByRole('button', { name: /^Copy · / }));
      expect(screen.getByRole('status')).toHaveTextContent('Copied');
      expect(screen.getByRole('button', { name: /^Copied · / })).toBeVisible();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
      expect(screen.getByRole('button', { name: /^Copy · / })).toBeVisible();
      expect(screen.getByRole('status')).toHaveTextContent('');
    } finally {
      vi.useRealTimers();
    }
  });
});
