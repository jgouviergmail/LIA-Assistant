import { useState, type ComponentProps } from 'react';
import { renderHook } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, waitFor, within } from '@/__tests__/test-utils';
import type { FigureState } from '@/hooks/useWritingFigure';

const language = vi.hoisted(() => ({ current: 'en' }));
const toast = vi.hoisted(() => ({ error: vi.fn(), warning: vi.fn() }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const en = (await import('../../../../locales/en/translation.json')).default;
  const fr = (await import('../../../../locales/fr/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
  return { useTranslation: () => ({ t: i18n.getFixedT(language.current) }) };
});
import { useFigureNotice, type FigureControls } from '../WordFigurePanel';
import { WordDocumentTools } from '../WordInsertBar';

beforeEach(() => {
  toast.error.mockClear();
  toast.warning.mockClear();
});

type Props = ComponentProps<typeof WordDocumentTools>;

function figures(overrides: Partial<FigureControls> = {}): FigureControls {
  return {
    imageOffered: true,
    locked: false,
    state: { phase: 'idle' },
    hasData: true,
    onImage: vi.fn(),
    onChart: vi.fn(),
    onInsertKept: vi.fn(),
    onDismiss: vi.fn(),
    ...overrides,
  };
}

function tools(overrides: Partial<Props> = {}): Props {
  return {
    lng: 'en',
    hasCursor: true,
    insertion: {
      image: vi.fn(),
      table: vi.fn(),
      retry: vi.fn(),
      disabled: false,
      busy: false,
      failed: false,
      retryable: false,
      message: 'Inserts at the cursor.',
      cellLimit: 400,
    },
    figures: figures(),
    ...overrides,
  };
}

it('names the two figure commands beside the insertions, in English and in French', () => {
  const { unmount } = renderWithProviders(<WordDocumentTools {...tools()} />);
  const group = screen.getByRole('group', { name: 'Insert' });
  expect(within(group).getByRole('button', { name: 'Generate an image' })).toHaveAttribute(
    'aria-expanded',
    'false'
  );
  expect(within(group).getByRole('button', { name: 'Chart from the selection' })).toHaveAttribute(
    'aria-expanded',
    'false'
  );
  unmount();

  language.current = 'fr';
  try {
    renderWithProviders(<WordDocumentTools {...tools({ lng: 'fr' })} />);
    expect(screen.getByRole('button', { name: 'Générer une image' })).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Graphique depuis la sélection' })
    ).toBeInTheDocument();
  } finally {
    language.current = 'en';
  }
});

it('offers the chart alone where the instance draws no image', () => {
  renderWithProviders(
    <WordDocumentTools {...tools({ figures: figures({ imageOffered: false }) })} />
  );
  expect(screen.queryByRole('button', { name: 'Generate an image' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Chart from the selection' })).toBeInTheDocument();
});

it('asks for an image from its description, typed in a line under the row', async () => {
  const user = userEvent.setup();
  const onImage = vi.fn();
  renderWithProviders(<WordDocumentTools {...tools({ figures: figures({ onImage }) })} />);
  const toggle = screen.getByRole('button', { name: 'Generate an image' });

  await user.click(toggle);
  expect(toggle).toHaveAttribute('aria-expanded', 'true');
  const form = screen.getByRole('form', { name: 'Generate an image' });
  const field = within(form).getByRole('textbox', { name: 'Describe the image' });
  const send = within(form).getByRole('button', { name: 'Generate' });
  // Nothing is asked for an image nobody described, and the field says what is missing.
  expect(send).toHaveAttribute('aria-disabled', 'true');
  expect(field).toHaveAccessibleDescription('Describe the image you want.');
  await user.click(send);
  expect(onImage).not.toHaveBeenCalled();

  await user.type(field, '  A lighthouse at dusk  ');
  expect(send).not.toHaveAttribute('aria-disabled');
  expect(field).toHaveAccessibleDescription(/inserts it at the cursor/);
  await user.click(send);
  expect(onImage).toHaveBeenCalledExactlyOnceWith('A lighthouse at dusk');
});

it('waits for a caret before an image, and for selected data before a chart', async () => {
  const user = userEvent.setup();
  const onChart = vi.fn();
  renderWithProviders(
    <WordDocumentTools
      {...tools({ hasCursor: false, figures: figures({ hasData: false, onChart }) })}
    />
  );

  await user.click(screen.getByRole('button', { name: 'Generate an image' }));
  const description = screen.getByRole('textbox', { name: 'Describe the image' });
  await user.type(description, 'A lighthouse');
  expect(description).toHaveAccessibleDescription(
    'Place the cursor in an editable part of the document.'
  );
  expect(screen.getByRole('button', { name: 'Generate' })).toHaveAttribute('aria-disabled', 'true');

  // The other figure takes the line: one form at a time.
  await user.click(screen.getByRole('button', { name: 'Chart from the selection' }));
  expect(screen.queryByRole('textbox', { name: 'Describe the image' })).not.toBeInTheDocument();
  const request = screen.getByRole('textbox', { name: 'Title or chart type (optional)' });
  expect(request).toHaveAccessibleDescription('Select a table or a series of figures first.');
  await user.click(screen.getByRole('button', { name: 'Create the chart' }));
  expect(onChart).not.toHaveBeenCalled();
});

it('asks for a chart of the selection, its title optional', async () => {
  const user = userEvent.setup();
  const onChart = vi.fn();
  renderWithProviders(<WordDocumentTools {...tools({ figures: figures({ onChart }) })} />);

  await user.click(screen.getByRole('button', { name: 'Chart from the selection' }));
  await user.click(screen.getByRole('button', { name: 'Create the chart' }));
  expect(onChart).toHaveBeenLastCalledWith('');
  await user.type(
    screen.getByRole('textbox', { name: 'Title or chart type (optional)' }),
    'Sales, as a line'
  );
  await user.click(screen.getByRole('button', { name: 'Create the chart' }));
  expect(onChart).toHaveBeenLastCalledWith('Sales, as a line');
});

it('keeps the line of a figure under way open, says what it does, and guards a second send', async () => {
  const user = userEvent.setup();
  const onImage = vi.fn();
  const waiting: FigureState = { phase: 'waiting', kind: 'image', job: 'job' };
  renderWithProviders(
    <WordDocumentTools {...tools({ figures: figures({ state: waiting, onImage }) })} />
  );

  // Nobody opened the line: the figure under way did.
  const form = screen.getByRole('form', { name: 'Generate an image' });
  expect(within(form).getByRole('status')).toHaveTextContent(/Generating the image/);
  const send = within(form).getByRole('button', { name: 'Generate' });
  expect(send).toHaveAttribute('aria-busy', 'true');
  await user.type(within(form).getByRole('textbox', { name: 'Describe the image' }), 'Another');
  await user.click(send);
  expect(onImage).not.toHaveBeenCalled();
});

it.each([
  ['writing_image_switched_off', /turned off in your settings/],
  ['writing_chart_unfaithful', /did not match the selected figures exactly/],
  ['writing_assist_busy', /already/i],
  ['a_code_nobody_declared', 'The figure could not be produced. Nothing was inserted.'],
])('tells why no figure was produced (%s) and lets the person close it', async (code, words) => {
  const user = userEvent.setup();
  const onDismiss = vi.fn();
  const failed: FigureState = { phase: 'failed', kind: 'chart', code };
  renderWithProviders(
    <WordDocumentTools {...tools({ figures: figures({ state: failed, onDismiss }) })} />
  );

  const alert = screen.getByRole('alert');
  expect(alert).toHaveTextContent(words);
  await user.click(within(alert).getByRole('button', { name: 'Close' }));
  expect(onDismiss).toHaveBeenCalledOnce();
});

/** The tools over a figure whose chart request is refused, then closed. */
function RefusedChart() {
  const [state, setState] = useState<FigureState>({ phase: 'idle' });
  return (
    <WordDocumentTools
      {...tools({
        figures: figures({
          state,
          onChart: () =>
            setState({ phase: 'failed', kind: 'chart', code: 'writing_chart_no_data' }),
          onDismiss: () => setState({ phase: 'idle' }),
        }),
      })}
    />
  );
}

it('hands the keyboard on when a refusal is closed, never back to the top of the page', async () => {
  const user = userEvent.setup();
  renderWithProviders(<RefusedChart />);
  await user.click(screen.getByRole('button', { name: 'Chart from the selection' }));
  const send = screen.getByRole('button', { name: 'Create the chart' });
  await user.click(send);
  const close = within(screen.getByRole('alert')).getByRole('button', { name: 'Close' });

  close.focus();
  await user.keyboard('{Enter}');

  // The pressed button left with its alert: the request it answered takes the focus.
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  await waitFor(() => expect(send).toHaveFocus());
});

it('says, wherever the person is, a figure that ends badly long after it was asked for', () => {
  const waiting: FigureState = { phase: 'waiting', kind: 'image', job: 'job' };
  const failed: FigureState = { phase: 'failed', kind: 'image', code: 'writing_image_failed' };
  const { rerender } = renderHook<void, { state: FigureState }>(
    ({ state }) => useFigureNotice('en', state),
    { initialProps: { state: waiting } }
  );
  expect(toast.error).not.toHaveBeenCalled();

  rerender({ state: failed });
  expect(toast.error).toHaveBeenCalledExactlyOnceWith(
    'The image could not be generated. Nothing was inserted.'
  );
  // The same state read again (a re-render) is not news.
  rerender({ state: { ...failed } });
  expect(toast.error).toHaveBeenCalledOnce();

  // A picture the editor could not place is news too: it waits for the person.
  rerender({ state: { phase: 'placing', kind: 'image' } });
  rerender({
    state: { phase: 'kept', kind: 'image', file: new File(['x'], 'figure.png'), alt: 'x' },
  });
  expect(toast.warning).toHaveBeenCalledExactlyOnceWith(
    expect.stringContaining('stays in your generated files')
  );
});

it('does not repeat a refusal given at once, nor announce a picture that was inserted', () => {
  const { rerender } = renderHook<void, { state: FigureState }>(
    ({ state }) => useFigureNotice('en', state),
    { initialProps: { state: { phase: 'asking', kind: 'chart' } } }
  );
  // Refused while the person still reads the line they asked in.
  rerender({ state: { phase: 'failed', kind: 'chart', code: 'writing_assist_busy' } });
  // Asked again, produced and placed: the picture in the document says it.
  rerender({ state: { phase: 'waiting', kind: 'chart', job: 'job' } });
  rerender({ state: { phase: 'placing', kind: 'chart' } });
  rerender({ state: { phase: 'placed', kind: 'chart' } });

  expect(toast.error).not.toHaveBeenCalled();
  expect(toast.warning).not.toHaveBeenCalled();
});

it('keeps a picture the editor could not take, to be inserted at the caret', async () => {
  const user = userEvent.setup();
  const onInsertKept = vi.fn();
  const kept: FigureState = {
    phase: 'kept',
    kind: 'image',
    file: new File(['x'], 'figure.png', { type: 'image/png' }),
    alt: 'A lighthouse',
  };
  const { rerender } = renderWithProviders(
    <WordDocumentTools
      {...tools({ hasCursor: false, figures: figures({ state: kept, onInsertKept }) })}
    />
  );
  const alert = screen.getByRole('alert');
  expect(alert).toHaveTextContent(/stays in your generated files/);
  const insert = within(alert).getByRole('button', { name: 'Insert at the cursor' });
  // No caret yet: the command says so and does nothing.
  expect(insert).toHaveAttribute('aria-disabled', 'true');
  await user.click(insert);
  expect(onInsertKept).not.toHaveBeenCalled();

  rerender(
    <WordDocumentTools
      {...tools({ hasCursor: true, figures: figures({ state: kept, onInsertKept }) })}
    />
  );
  await user.click(screen.getByRole('button', { name: 'Insert at the cursor' }));
  expect(onInsertKept).toHaveBeenCalledOnce();
});

it('says a figure was inserted, and nothing can be asked of a locked document', async () => {
  const user = userEvent.setup();
  const onChart = vi.fn();
  const placed: FigureState = { phase: 'placed', kind: 'chart' };
  renderWithProviders(
    <WordDocumentTools {...tools({ figures: figures({ state: placed, locked: true, onChart }) })} />
  );
  expect(screen.getByRole('status')).toHaveTextContent('The chart was inserted.');
  // The commands of a locked document wait like the rest of their row.
  for (const name of ['Generate an image', 'Chart from the selection'])
    expect(screen.getByRole('button', { name })).toHaveAttribute('aria-disabled', 'true');
  const send = screen.getByRole('button', { name: 'Create the chart' });
  expect(send).toHaveAttribute('aria-disabled', 'true');
  await user.click(send);
  expect(onChart).not.toHaveBeenCalled();
});
