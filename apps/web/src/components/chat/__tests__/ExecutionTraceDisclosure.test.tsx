/**
 * ExecutionTraceDisclosure — collapsed backstage record (Lot 2 P2-V1).
 *
 * Oracles are role/name and visible state (repo a11y contract): a native
 * disclosure button with a stable accessible name, collapsed by default,
 * expanding to the grouped steps + reasoning. Renders nothing without a trace.
 */

import { beforeEach, describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { ExecutionTraceDisclosure } from '@/components/chat/ExecutionTraceDisclosure';
import type { ExecutionTrace } from '@/types/execution-trace';

/** The app's language, which numbers are written in. */
const { reader } = vi.hoisted(() => ({ reader: { language: 'en' } }));

// Identity translator; handles count + seconds interpolation used by the label.
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.count === 'number') return `${key}:${opts.count}`;
      if (opts && opts.seconds !== undefined) return `${key}:${opts.seconds}`;
      return key;
    },
    i18n: reader,
  }),
}));

beforeEach(() => {
  reader.language = 'en';
});

function trace(overrides: Partial<ExecutionTrace> = {}): ExecutionTrace {
  return {
    steps: [
      { emoji: '🧭', label: 'Analyse', category: 'system' },
      { emoji: '📧', label: 'Envoi email', category: 'tool' },
    ],
    reasoning: '',
    durationMs: 4200,
    ...overrides,
  };
}

describe('ExecutionTraceDisclosure', () => {
  it('renders nothing without a trace', () => {
    const { container } = render(<ExecutionTraceDisclosure trace={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing for an empty trace (no steps)', () => {
    const { container } = render(<ExecutionTraceDisclosure trace={trace({ steps: [] })} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows a collapsed summary with step count and duration', () => {
    render(<ExecutionTraceDisclosure trace={trace()} />);

    const toggle = screen.getByRole('button', { name: 'chat.trace.aria_toggle' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    // Mock translator echoes key:count — the real i18next resolves the
    // summary_one/_other plurals (keys present in all 6 locales).
    expect(screen.getByText(/chat\.trace\.summary:2/)).toBeInTheDocument();
    expect(screen.getByText(/chat\.trace\.duration:4\.2/)).toBeInTheDocument();
    // Steps are hidden while collapsed.
    expect(screen.queryByText('Envoi email')).not.toBeInTheDocument();
  });

  it('expands to reveal the steps on click', async () => {
    render(<ExecutionTraceDisclosure trace={trace()} />);

    const toggle = screen.getByRole('button', { name: 'chat.trace.aria_toggle' });
    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Analyse')).toBeInTheDocument();
    expect(screen.getByText('Envoi email')).toBeInTheDocument();
  });

  it('says what a step did after its label (2026-10-24)', async () => {
    render(
      <ExecutionTraceDisclosure
        trace={trace({
          steps: [
            {
              emoji: '🔍',
              label: 'Recherche...',
              category: 'tool',
              outcome: { calls: 2, found: 12, failed: 1 },
            },
          ],
        })}
      />
    );
    await userEvent.click(screen.getByRole('button', { name: 'chat.trace.aria_toggle' }));

    const details = screen.getByText(/execution\.outcome\.found:12/);
    expect(details).toHaveTextContent(
      'execution.outcome.leadexecution.outcome.calls:2execution.outcome.joiner' +
        'execution.outcome.found:12execution.outcome.joinerexecution.outcome.failed:1'
    );
    // The label stops announcing work in progress once it says what it did.
    expect(details.parentElement).toHaveTextContent(/^Rechercheexecution\.outcome\.lead/);
  });

  it('shows the reasoning block when present (expanded)', async () => {
    render(<ExecutionTraceDisclosure trace={trace({ reasoning: 'I weighed the options.' })} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.trace.aria_toggle' }));

    expect(screen.getByText('chat.trace.reasoning_title')).toBeInTheDocument();
    expect(screen.getByText('I weighed the options.')).toBeInTheDocument();
  });

  it('states the TRUE total in the summary when steps were omitted (Lot C)', () => {
    render(<ExecutionTraceDisclosure trace={trace({ omittedSteps: 25 })} />);

    // 2 kept steps + 25 omitted = 27: a shown count is exact, or it does not exist.
    expect(screen.getByText(/chat\.trace\.summary:27/)).toBeInTheDocument();
  });

  it('reveals the omitted-steps line in the expanded panel (Lot C)', async () => {
    render(<ExecutionTraceDisclosure trace={trace({ omittedSteps: 25 })} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.trace.aria_toggle' }));

    expect(screen.getByText(/chat\.trace\.omitted:25/)).toBeInTheDocument();
  });

  it('shows no omitted line when nothing was omitted (Lot C)', async () => {
    render(<ExecutionTraceDisclosure trace={trace()} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.trace.aria_toggle' }));

    expect(screen.queryByText(/chat\.trace\.omitted/)).not.toBeInTheDocument();
  });

  it('omits the duration when the trace has none', () => {
    render(<ExecutionTraceDisclosure trace={trace({ durationMs: undefined })} />);
    expect(screen.queryByText(/chat\.trace\.duration/)).not.toBeInTheDocument();
  });

  it.each([
    ['fr', 41_900, '41,9'],
    ['de', 41_900, '41,9'],
    ['en', 41_900, '41.9'],
    ['fr', 6_000, '6,0'],
  ])('writes the duration in the app language (%s, %d ms: %s)', (language, durationMs, shown) => {
    reader.language = language;
    render(<ExecutionTraceDisclosure trace={trace({ durationMs })} />);
    expect(screen.getByText(`chat.trace.duration:${shown}`)).toBeInTheDocument();
  });

  it('also writes the count alone, the form a phone reads (2026-12-12)', () => {
    render(<ExecutionTraceDisclosure trace={trace({ omittedSteps: 25 })} />);
    const toggle = screen.getByRole('button', { name: 'chat.trace.aria_toggle' });
    // Which of the two shows is the stylesheet's (`sm`), proven in a browser
    // (e2e/smoke/chat-reply-context.spec.ts); both state the same exact total.
    expect(within(toggle).getByText('27', { exact: true })).toBeInTheDocument();
    expect(within(toggle).getByText('chat.trace.summary:27')).toBeInTheDocument();
  });
});
