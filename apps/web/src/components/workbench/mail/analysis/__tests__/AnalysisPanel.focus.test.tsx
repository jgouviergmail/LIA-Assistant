/**
 * The inbox analysis keeps the keyboard where a re-read or an act moves its mails (owner rule
 * 2026-11-26: a refresh never loses the focus). A dismissed or binned mail leaves its row, a
 * correction moves a mail into another section, a chip whose count fell to nothing leaves: the
 * focus goes to the same mail where it now stands, else to the one now at its place, never to
 * the page. The browser's own blur of a MOVED node is Playwright's to prove; jsdom proves the
 * removals and remounts below.
 */
import { describe, expect, it, vi } from 'vitest';

import {
  mailAnalysisCountsFixture,
  mailAnalysisPanelFixture,
  mailAnalysisRowFixture,
} from '@/__tests__/fixtures/mail-analysis';
import { act, renderWithProviders } from '@/__tests__/test-utils';
import type { MailAnalysisState } from '@/hooks/useMailAnalysis';
import type { MailAnalysisPanel, MailAnalysisRow, MailCategory } from '@/types/mail-analysis';

const { desktop } = vi.hoisted(() => ({ desktop: { value: true } }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => desktop.value }));

import { AnalysisPanel, type AnalysisPanelProps } from '../AnalysisPanel';

function row(id: string, category: MailCategory): MailAnalysisRow {
  return mailAnalysisRowFixture({ id, message_id: `m-${id}`, category });
}

function panelOf(rows: MailAnalysisRow[]): MailAnalysisPanel {
  const counts: Partial<Record<MailCategory, number>> = {};
  for (const item of rows) {
    if (item.category) counts[item.category] = (counts[item.category] ?? 0) + 1;
  }
  return mailAnalysisPanelFixture({ rows, counts: mailAnalysisCountsFixture(counts) });
}

const done = async () => ({ done: true }) as const;

function analysisOf(panel: MailAnalysisPanel): MailAnalysisState {
  return {
    panel,
    firstLoad: false,
    refreshing: false,
    reading: false,
    error: null,
    category: null,
    setCategory: vi.fn(),
    canShowMore: false,
    showMore: vi.fn(),
    pending: new Set(),
    switching: false,
    setEnabled: done,
    setAttachmentText: done,
    dismiss: done,
    retry: done,
    correct: done,
    trash: async () => undefined,
    file: async () => undefined,
    askWholeInbox: done,
    stop: done,
    resume: done,
    refresh: async () => undefined,
  };
}

function propsOf(rows: MailAnalysisRow[]): AnalysisPanelProps {
  const panel = panelOf(rows);
  return {
    lng: 'en',
    zone: 'UTC',
    analysis: analysisOf(panel),
    panel,
    id: 'analysis',
    actsOpen: true,
    expanded: false,
    onExpand: vi.fn(),
    onFold: vi.fn(),
    onWholeInbox: vi.fn(),
    openHref: id => `/en/dashboard/tools/mail?id=${id}`,
    trashMail: async ids => ids,
    onRefused: vi.fn(),
    gestures: null,
    onCorrect: vi.fn(),
    onUnsubscribe: vi.fn(),
  };
}

const keyed = (key: string) => document.querySelector<HTMLElement>(`[data-focus-key="${key}"]`);

/** The first control of a mail's row: where the keyboard lands on it. */
function firstControlOf(key: string): HTMLElement {
  const found = keyed(key)?.querySelector<HTMLElement>('button, [href]');
  if (!found) throw new Error(`no control in ${key}`);
  return found;
}

describe.each([
  ['the table', true],
  ['the cards', false],
])('the inbox analysis keeps the keyboard, in %s', (_, wide) => {
  it('hands it to the mail now at the place of one that left', () => {
    desktop.value = wide;
    const view = renderWithProviders(
      <AnalysisPanel
        {...propsOf([row('a', 'urgent'), row('b', 'action'), row('c', 'important')])}
      />
    );
    act(() => firstControlOf('mail:b').focus());
    view.rerender(<AnalysisPanel {...propsOf([row('a', 'urgent'), row('c', 'important')])} />);
    expect(firstControlOf('mail:c')).toHaveFocus();
  });

  it('follows a mail a correction moved into another section', () => {
    desktop.value = wide;
    const view = renderWithProviders(
      <AnalysisPanel {...propsOf([row('a', 'urgent'), row('b', 'action')])} />
    );
    act(() => firstControlOf('mail:b').focus());
    view.rerender(<AnalysisPanel {...propsOf([row('a', 'urgent'), row('b', 'billing')])} />);
    expect(keyed('section:billing')?.contains(document.activeElement)).toBe(true);
    expect(keyed('mail:b')?.contains(document.activeElement)).toBe(true);
  });
});

describe('the chips of the inbox analysis', () => {
  it('hand the focus to a neighbour when a chip leaves with its last mail', () => {
    desktop.value = true;
    const view = renderWithProviders(
      <AnalysisPanel {...propsOf([row('a', 'urgent'), row('b', 'action')])} />
    );
    act(() => keyed('chip:action')?.focus());
    view.rerender(<AnalysisPanel {...propsOf([row('a', 'urgent')])} />);
    expect(keyed('chip:action')).toBeNull();
    expect(keyed('chip:urgent')).toHaveFocus();
  });
});
