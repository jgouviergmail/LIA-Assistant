/**
 * The inbox analysis' cards (below `lg`), after the owner's adjustments of 2026-11-27: a card's
 * head is the category's icon (its words said to a reader only), a bill's amount beside it —
 * signed, green coming in, red going out —, the sender's name over its address, when it arrived,
 * and the gestures folded in a « ⋮ » named after the sender. The day a mail asks something by
 * opens what to remember, since no words of the category stand on the card any more.
 */
import userEvent from '@testing-library/user-event';
import { act } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ROW_WIDTH, SLIDE_START, slideFinger } from '@/__tests__/finger-slide';
import { mailAnalysisRowFixture } from '@/__tests__/fixtures/mail-analysis';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { MailAnalysisRow, MailBill, MailCategory } from '@/types/mail-analysis';

import { AnalysisCards } from '../AnalysisCards';
import type { RowContext } from '../AnalysisRowParts';

const PREFIX = 'workbench.mail.analysis';
const NOW = new Date('2026-11-27T10:00:00Z');

const BILL: MailBill = {
  merchant: 'Fibre Plus',
  subject: 'Internet, November',
  direction: 'debit',
  amount: '34.99',
  currency: 'EUR',
  recurrence: 'monthly',
  payment: 'automatic',
};

function contextOf(): RowContext {
  return {
    lng: 'en',
    zone: 'UTC',
    now: NOW,
    actsOpen: true,
    openHref: id => `/en/dashboard/tools/mail?id=${id}`,
    busy: false,
    onDismiss: vi.fn(),
    onRetry: vi.fn(),
    onCorrect: vi.fn(),
    onUnsubscribe: null,
    onDelete: vi.fn(),
    onFile: null,
    gestures: null,
    stopped: false,
  };
}

const NO_TOTALS: Record<MailCategory, number> = {
  urgent: 0,
  action: 0,
  important: 0,
  information: 0,
  billing: 0,
  noise: 0,
};

function cards(
  main: MailAnalysisRow[],
  billing: MailAnalysisRow[] = [],
  context: RowContext = contextOf()
) {
  return renderWithProviders(
    <AnalysisCards
      lng="en"
      sections={{ main, billing, noise: [] }}
      totals={{ ...NO_TOTALS, billing: billing.length }}
      contextOf={() => context}
      group={null}
    />
  );
}

const card = (sender: string) =>
  screen.getAllByRole('listitem').find(item => within(item).queryByText(sender) !== null);

describe('AnalysisCards — a card’s head', () => {
  it('draws the category as an icon, its words said to a reader only', () => {
    cards([mailAnalysisRowFixture({ id: 'u', category: 'urgent', sender_name: 'Claire Martin' })]);
    const head = card('Claire Martin');

    expect(head).toBeDefined();
    const words = within(head as HTMLElement).getByText(`${PREFIX}.categories.urgent`);
    expect(words).toHaveClass('sr-only');
  });

  it('puts the sender’s name over its address beside the icon, the address alone when no name', () => {
    cards([
      mailAnalysisRowFixture({
        id: 'a',
        sender_name: 'Claire Martin',
        sender_address: 'claire@example.org',
      }),
      mailAnalysisRowFixture({ id: 'b', sender_name: '', sender_address: 'thomas@example.org' }),
    ]);

    const named = card('Claire Martin') as HTMLElement;
    const name = within(named).getByText('Claire Martin');
    expect(name.nextElementSibling?.textContent).toBe('claire@example.org');
    const alone = card('thomas@example.org') as HTMLElement;
    expect(within(alone).getAllByText('thomas@example.org')).toHaveLength(1);
  });

  it('says who the sender is to the reader under the head, never the address twice', () => {
    cards([
      mailAnalysisRowFixture({
        id: 'c',
        sender_name: 'Claire Martin',
        sender_address: 'claire@example.org',
        sender_kind: 'contact',
      }),
      mailAnalysisRowFixture({
        id: 'u',
        sender_name: 'City library',
        sender_address: 'news@library.example.org',
        sender_kind: 'unknown',
      }),
    ]);

    expect(
      within(card('Claire Martin') as HTMLElement).getByText(`${PREFIX}.sender_contact`)
    ).toBeInTheDocument();
    expect(
      within(card('City library') as HTMLElement).getAllByText('news@library.example.org')
    ).toHaveLength(1);
  });

  it('folds its gestures in a « ⋮ » named after the sender, every one of them inside', async () => {
    const user = userEvent.setup();
    const context = contextOf();
    cards(
      [mailAnalysisRowFixture({ id: 'u', message_id: 'm-u', sender_name: 'Claire Martin' })],
      [],
      context
    );

    await user.click(screen.getByRole('button', { name: `${PREFIX}.row_actions` }));

    const items = (await screen.findAllByRole('menuitem')).map(item => item.textContent);
    expect(items).toEqual([
      `${PREFIX}.open`,
      `${PREFIX}.classify`,
      `${PREFIX}.dismiss`,
      'workbench.mail.trash',
    ]);
    const open = screen.getByRole('menuitem', { name: `${PREFIX}.open` });
    expect(open).toHaveAttribute('href', '/en/dashboard/tools/mail?id=m-u');
    await user.click(screen.getByRole('menuitem', { name: 'workbench.mail.trash' }));
    expect(context.onDelete).toHaveBeenCalledTimes(1);
  });

  it('opens what to remember with the day the mail asks something by', () => {
    cards([
      mailAnalysisRowFixture({
        id: 'd',
        sender_name: 'Claire Martin',
        category: 'action',
        deadline_on: '2026-11-28',
        summary: 'Confirm the room.',
      }),
    ]);

    // The category's button still names it (to a reader); the words open the summary.
    const [inButton, inWords] = within(card('Claire Martin') as HTMLElement).getAllByText(
      `${PREFIX}.deadline_tomorrow`
    );
    expect(inButton.closest('button')).not.toBeNull();
    expect(inWords.closest('button')).toBeNull();
    expect(inWords.parentElement?.textContent).toContain('Confirm the room.');
  });
});

describe('AnalysisCards — a bill’s amount', () => {
  it.each([
    ['debit', '−34.99', 'text-destructive'],
    ['credit', '+34.99', 'text-success'],
  ] as const)('signs a %s and gives it its colour', (direction, signed, tone) => {
    cards(
      [],
      [
        mailAnalysisRowFixture({
          id: 'bill',
          category: 'billing',
          sender_name: 'Fibre Plus',
          bill: { ...BILL, direction },
        }),
      ]
    );

    const amount = screen.getByText(new RegExp(`^${signed.replace('+', '\\+')}`));
    expect(amount).toHaveClass(tone);
  });

  it('stays neutral and unsigned when the mail does not say which way the money goes', () => {
    cards(
      [],
      [
        mailAnalysisRowFixture({
          id: 'bill',
          category: 'billing',
          sender_name: 'Fibre Plus',
          bill: { ...BILL, direction: null },
        }),
      ]
    );

    const amount = screen.getByText(/^34\.99/);
    expect(amount).not.toHaveClass('text-destructive');
    expect(amount).not.toHaveClass('text-success');
  });

  it('draws no amount where the mail states none', () => {
    cards(
      [],
      [
        mailAnalysisRowFixture({
          id: 'bill',
          category: 'billing',
          sender_name: 'Fibre Plus',
          bill: { ...BILL, amount: '' },
        }),
      ]
    );

    expect(screen.queryByText(/34\.99/)).toBeNull();
  });
});

describe('AnalysisCards — a slide either way puts the mail in the trash (owner, 2026-12-05)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function slid(context: RowContext, x: number) {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
      DOMRect.fromRect({ width: ROW_WIDTH, height: 120 })
    );
    cards([mailAnalysisRowFixture({ id: 'u', sender_name: 'Claire Martin' })], [], context);
    const surface = card('Claire Martin')?.querySelector('[data-swipe-surface]');
    if (!surface) throw new Error('the card does not slide');
    slideFinger(surface, x);
  }

  it.each([
    ['left', SLIDE_START.x - 120],
    ['right', SLIDE_START.x + 120],
  ])('runs the delete its « ⋮ » holds when slid %s', async (_way, x) => {
    const context = { ...contextOf(), onDelete: vi.fn(() => Promise.resolve()) };

    slid(context, x);

    await act(async () => undefined);
    expect(context.onDelete).toHaveBeenCalledTimes(1);
  });

  it('does not slide while its last act is on its way', async () => {
    const context = { ...contextOf(), busy: true, onDelete: vi.fn() };

    slid(context, SLIDE_START.x - 120);

    await act(async () => undefined);
    expect(context.onDelete).not.toHaveBeenCalled();
  });
});
