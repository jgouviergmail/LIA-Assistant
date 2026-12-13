/**
 * MailAnalysisBar — the inbox analysis above the Tools' mailbox, with its real hook over a
 * mocked API and the real English and French words.
 *
 * What is proven: nothing shows where the analysis is not mounted, nor where it is off and not
 * offered; offered and off, one line turns it on; on, the folded bar names every count in words
 * and unfolds the panel, whose fold button then holds the focus, and folding gives it back; the
 * chips filter the panel's read and say which is pressed; a row opens its mail in the reader and
 * leaves when removed; what stands in the way is said (paused, switched off — then no act that
 * starts work is offered); the foot says what the analysis did and cost today; « Analyse my
 * inbox » says the count and the cost before anything is asked, and asks only then. What a mail
 * brings is proposed by what it is and when, and opens the Tools' own form prefilled — an
 * appointment at someone's on the address the address book holds for the one contact the name
 * finds, none guessed; an answer in the composer on the mail read whole; a listed record where it
 * lives —, never a form whose tool is not ready.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  mailAnalysisCountsFixture,
  mailAnalysisPanelFixture,
  mailAnalysisRowFixture,
} from '@/__tests__/fixtures/mail-analysis';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { Language } from '@/i18n/settings';
import type { ApplicationHandoff, ApplicationHandoffKind } from '@/lib/workbench/handoff';
import type { ComposerTarget } from '@/lib/workbench/mail-compose';
import type { MailSourceRef, RecordRef } from '@/lib/workbench/record-sources';
import type { MailMessage } from '@/lib/workbench/types';
import type {
  MailAnalysisPanel,
  MailAnalysisWholeInbox,
  MailItem,
  MailLabel,
} from '@/types/mail-analysis';

import enTranslations from '../../../../../../locales/en/translation.json';
import frTranslations from '../../../../../../locales/fr/translation.json';

const { api, toast, words, desktop } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
  words: { language: 'en' as 'en' | 'fr' },
  desktop: { value: false },
}));

/** The real words of a key, interpolated, its plural chosen by `count`. */
function translate(key: string, values?: Record<string, unknown>): string {
  const book: unknown = words.language === 'fr' ? frTranslations : enTranslations;
  const lookUp = (path: string): unknown =>
    path.split('.').reduce<unknown>((node, part) => {
      return typeof node === 'object' && node !== null ? Reflect.get(node, part) : undefined;
    }, book);
  const count = values?.count;
  const plural =
    typeof count === 'number' ? lookUp(`${key}_${count === 1 ? 'one' : 'other'}`) : undefined;
  const found = plural ?? lookUp(key);
  const text = typeof found === 'string' ? found : key;
  return text.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(values?.[name] ?? ''));
}

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: translate, i18n: { language: words.language } }),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: translate, i18n: { language: words.language } }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), error: vi.fn(), warn: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => desktop.value }));

import { useMailAnalysis } from '@/hooks/useMailAnalysis';

import { MailAnalysisBar } from '../MailAnalysisBar';
import { useMailAnalysisSignalStore } from '@/stores/mailAnalysisStore';

let panel: MailAnalysisPanel;
let estimate: MailAnalysisWholeInbox;
/** What the analysis says to remember of the invitation. */
const INVITE_SUMMARY = 'The Martins invite you on Saturday the 5th; bring them flowers.';
const trashMail = vi.fn<(messageIds: string[]) => Promise<readonly string[]>>();
const fileMail = vi.fn<(messageId: string, label: MailLabel) => Promise<boolean>>();
const gestures = {
  go: vi.fn<(handoff: ApplicationHandoff) => void>(),
  offers: vi.fn<(kind: ApplicationHandoffKind) => boolean>(),
  reply: vi.fn<(message: MailMessage) => void>(),
  compose: vi.fn<(target: ComposerTarget) => void>(),
  offerChange: vi.fn<(record: RecordRef, source: MailSourceRef) => void>(),
};
/** What the address book and the mailbox answer, by path; the panel's own reads else. */
let reads: Record<string, () => Promise<unknown>>;

function Harness({ mounted = true, actsOpen = true }: { mounted?: boolean; actsOpen?: boolean }) {
  const analysis = useMailAnalysis(mounted);
  return (
    <MailAnalysisBar
      lng={words.language as Language}
      zone="UTC"
      analysis={analysis}
      mounted={mounted}
      actsOpen={actsOpen}
      openHref={id => `/en/dashboard/tools/mail?id=${id}`}
      trashMail={trashMail}
      fileMail={fileMail}
      gestures={gestures}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  words.language = 'en';
  desktop.value = false;
  panel = mailAnalysisPanelFixture({
    rows: [
      mailAnalysisRowFixture({ id: 'urgent', message_id: 'm-urgent', category: 'urgent' }),
      mailAnalysisRowFixture({
        id: 'bill',
        message_id: 'm-bill',
        category: 'billing',
        sender_name: 'Fibre Plus',
        summary: 'Your November invoice.',
        bill: {
          merchant: 'Fibre Plus',
          subject: 'Internet, November',
          direction: 'debit',
          amount: '34,99',
          currency: 'EUR',
          recurrence: 'monthly',
          payment: 'automatic',
        },
      }),
    ],
    counts: mailAnalysisCountsFixture({ urgent: 1, billing: 1 }, { pending: 2 }),
    today: { mails: 46, cost_eur: 0.009 },
  });
  estimate = {
    mails: 120,
    complete: false,
    cost_eur: 0.0018,
    analysed: 40,
    again_cost_eur: 0.0024,
    tracked_max: 1000,
  };
  // The senders classed: none, unless a test lists some.
  reads = { '/mail-analysis/rules': () => Promise.resolve([]) };
  api.get.mockImplementation((path: string) => {
    const read = reads[path];
    if (read) return read();
    return Promise.resolve(path === '/mail-analysis/whole-inbox' ? estimate : panel);
  });
  gestures.offers.mockReturnValue(true);
  api.post.mockResolvedValue(undefined);
  api.patch.mockResolvedValue(undefined);
  api.put.mockResolvedValue(undefined);
  api.delete.mockResolvedValue(undefined);
  trashMail.mockImplementation(ids => Promise.resolve(ids));
});

/** How many times the panel was read. */
function panelReads(): number {
  return api.get.mock.calls.filter(([path]) => path === '/mail-analysis').length;
}

/** What the panel posted on its rows (a removal, a retry…). */
function itemPosts(): unknown[] {
  return api.post.mock.calls.filter(([path]) => String(path).includes('/items/'));
}

async function shown(props: { mounted?: boolean; actsOpen?: boolean } = {}) {
  const view = renderWithProviders(<Harness {...props} />);
  await waitFor(() => expect(api.get).toHaveBeenCalled());
  return view;
}

async function unfolded(props: { actsOpen?: boolean } = {}) {
  await shown(props);
  const bar = await screen.findByRole('button', { name: /^LIA, inbox analysis:/ });
  act(() => bar.click());
  return screen.findByRole('region', { name: 'LIA, inbox analysis' });
}

describe('MailAnalysisBar', () => {
  it('shows nothing where the analysis is not mounted', async () => {
    const { container } = renderWithProviders(<Harness mounted={false} />);

    expect(container).toBeEmptyDOMElement();
    expect(api.get).not.toHaveBeenCalled();
  });

  it('turns the analysis on from its one line when it is offered and was never on', async () => {
    panel = { ...panel, enabled: false, since_on: null };
    await shown();

    const turnOn = await screen.findByRole('button', { name: 'Turn on' });
    expect(screen.getByText('Let LIA sort your inbox.')).toBeInTheDocument();
    act(() => turnOn.click());

    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith(
        '/mail-analysis/settings',
        { enabled: true },
        undefined
      )
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("The analysis starts with today's e-mails.")
    );
  });

  it('shows nothing when the analysis is off and the operator does not offer it', async () => {
    panel = { ...panel, enabled: false };
    const { container } = await shown({ actsOpen: false });

    await waitFor(() => expect(screen.queryByRole('button', { name: 'Turn on' })).toBeNull());
    expect(container.textContent).toBe('');
  });

  it('keeps the pressed Retry of a failed first read busy, reads once, then hands the keyboard on', async () => {
    // The first read of the panel fails; the retry's read waits for the test to land it.
    let land: (answer: MailAnalysisPanel) => void = () => {};
    let panelReads = 0;
    reads['/mail-analysis'] = () => {
      panelReads += 1;
      if (panelReads === 1) return Promise.reject(new Error('down'));
      return new Promise<MailAnalysisPanel>(resolve => {
        land = resolve;
      });
    };
    const { user } = await shown();
    expect(await screen.findByText('The inbox analysis could not be read.')).toBeInTheDocument();
    const retry = screen.getByRole('button', { name: 'Retry' });

    await user.click(retry);
    await waitFor(() => expect(retry).toHaveAttribute('aria-busy', 'true'));
    await user.click(retry);

    expect(panelReads).toBe(2);
    expect(retry).toHaveFocus();

    await act(async () => land(panel));

    expect(
      await screen.findByRole('button', { name: /^LIA, inbox analysis:/ })
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
  });

  it('names every count in words on the folded bar, in English and in French', async () => {
    const { unmount } = await shown();
    expect(
      await screen.findByRole('button', {
        name: 'LIA, inbox analysis: 1 urgent, 1 bill, and 2 being analysed. Mailbox read at 09:16 AM.',
      })
    ).toHaveAttribute('aria-expanded', 'false');
    unmount();

    words.language = 'fr';
    await shown();
    expect(
      await screen.findByRole('button', {
        name: 'LIA, analyse de ta boîte : 1 urgent, 1 facture et 2 en cours. Boîte lue à 09:16.',
      })
    ).toBeInTheDocument();
  });

  it('unfolds into the panel, its fold button then holds the focus, and folding gives it back', async () => {
    const region = await unfolded();

    const fold = within(region).getByRole('button', { name: 'Fold the inbox analysis' });
    await waitFor(() => expect(fold).toHaveFocus());
    expect(window.localStorage.getItem('lia_workbench_mail_analysis_fold')).toBe('open');

    act(() => fold.click());
    const bar = await screen.findByRole('button', { name: /^LIA, inbox analysis:/ });
    await waitFor(() => expect(bar).toHaveFocus());
  });

  it('filters the panel by a category, saying which chip is pressed', async () => {
    const region = await unfolded();
    const group = within(region).getByRole('group', { name: 'Categories' });

    expect(within(group).getByRole('button', { name: /^All/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    act(() => within(group).getByRole('button', { name: 'Urgent, 1' }).click());

    await waitFor(() =>
      expect(api.get).toHaveBeenLastCalledWith('/mail-analysis', {
        params: { limit: 25, category: 'urgent' },
        signal: expect.any(AbortSignal),
      })
    );
    expect(within(group).getByRole('button', { name: 'Urgent, 1' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  });

  it('opens a mail in the reader, and takes a removed one out of the panel', async () => {
    const region = await unfolded();

    expect(
      within(region).getByRole('link', { name: 'Open the e-mail from Claire Martin' })
    ).toHaveAttribute('href', '/en/dashboard/tools/mail?id=m-urgent');
    act(() =>
      within(region)
        .getByRole('button', { name: 'Remove the e-mail from Claire Martin from the analysis' })
        .click()
    );

    expect(api.post).toHaveBeenCalledWith(
      '/mail-analysis/items/dismiss',
      { row_ids: ['urgent'] },
      undefined
    );
    expect(
      within(region).queryByRole('link', { name: 'Open the e-mail from Claire Martin' })
    ).toBeNull();
  });

  it('always offers to delete a mail, through the Tools’ own trash', async () => {
    const region = await unfolded({ actsOpen: false });

    const remove = within(region).getAllByRole('button', { name: /^Delete the e-mail from / });
    // On every row — the bills' and the noise's included —, whatever the operator's switch.
    expect(remove).toHaveLength(2);
    act(() =>
      within(region).getByRole('button', { name: 'Delete the e-mail from Claire Martin' }).click()
    );

    const before = panelReads();
    await waitFor(() => expect(trashMail).toHaveBeenCalledWith(['m-urgent']));
    // The Tools' act tells the analysis itself (`shared/inbox_moves`, 2026-12-03): once the
    // panel reads itself again, it has posted nothing of its own.
    await waitFor(() => expect(panelReads()).toBeGreaterThan(before));
    expect(itemPosts()).toEqual([]);
  });

  describe('filing a mail under the label LIA proposes', () => {
    const label: MailLabel = { kind: 'label', ref: 'Label_1', name: 'Invoices' };

    beforeEach(() => {
      panel = { ...panel, rows: [panel.rows[0], { ...panel.rows[1], label }] };
    });

    it('offers the label by its name, and files the mail through the Tools’ own act', async () => {
      fileMail.mockImplementation(() => {
        // The Tools' act told the analysis: its next reading has the proposal settled.
        panel = { ...panel, rows: [panel.rows[0], { ...panel.rows[1], label: null }] };
        return Promise.resolve(true);
      });
      const region = await unfolded();

      const chip = within(region).getByRole('button', {
        name: 'Apply the label “Invoices” to the e-mail from Fibre Plus',
      });
      expect(chip).toHaveTextContent('Apply the label “Invoices”');
      // The other row proposes none.
      expect(within(region).getAllByRole('button', { name: /^Apply the label/ })).toHaveLength(1);
      act(() => chip.click());

      await waitFor(() => expect(fileMail).toHaveBeenCalledWith('m-bill', label));
      await waitFor(() =>
        expect(within(region).queryByRole('button', { name: /^Apply the label/ })).toBeNull()
      );
      // Nothing of the analysis' own was posted: the Tools' act said it.
      expect(itemPosts()).toEqual([]);
    });

    it('says a folder as a place to file the mail in', async () => {
      panel = {
        ...panel,
        rows: [panel.rows[0], { ...panel.rows[1], label: { ...label, kind: 'folder' } }],
      };
      const region = await unfolded();

      expect(
        within(region).getByRole('button', {
          name: 'File the e-mail from Fibre Plus in “Invoices”',
        })
      ).toHaveTextContent('File in “Invoices”');
    });

    it('keeps the proposal when the Tools refused the act', async () => {
      fileMail.mockResolvedValue(false);
      const region = await unfolded();

      act(() =>
        within(region)
          .getByRole('button', { name: /^Apply the label “Invoices”/ })
          .click()
      );

      await waitFor(() => expect(fileMail).toHaveBeenCalledTimes(1));
      expect(within(region).getByRole('button', { name: /^Apply the label/ })).toBeInTheDocument();
    });
  });

  it('draws the bills apart, with their money as the mail writes it', async () => {
    desktop.value = true;
    const region = await unfolded();

    const bills = within(region).getByRole('region', { name: 'Billing' });
    // The matcher folds the no-break space the cell writes between the amount and its mark.
    expect(within(bills).getByText('34,99 €')).toBeInTheDocument();
    expect(within(bills).getByText('Monthly')).toBeInTheDocument();
    expect(within(bills).getByText('Debit')).toBeInTheDocument();
  });

  it('says a ceiling reached, and what the analysis did and cost today', async () => {
    panel = { ...panel, paused: true };
    const region = await unfolded();

    expect(within(region).getByText(/Paused: a spending limit is reached/)).toBeInTheDocument();
    expect(within(region).getByText('46 e-mails analysed today · €0.0090')).toBeInTheDocument();
  });

  it('offers no act that starts work while the operator has the analysis off', async () => {
    panel = {
      ...panel,
      rows: [mailAnalysisRowFixture({ id: 'failed', category: null, status: 'failed' })],
      counts: mailAnalysisCountsFixture({}, { failed: 1 }),
    };
    const region = await unfolded({ actsOpen: false });

    expect(within(region).getByText(/switched off on this instance/)).toBeInTheDocument();
    expect(within(region).queryByRole('button', { name: 'Analyse' })).toBeNull();
    expect(
      within(region).queryByRole('button', { name: /Analyse the e-mail .* again/ })
    ).toBeNull();
    // The record stays the person's to manage.
    expect(
      within(region).getByRole('button', { name: /Remove the e-mail .* from the analysis/ })
    ).toBeInTheDocument();
  });

  it('says the count and the cost before the whole inbox is asked, and asks only then', async () => {
    const region = await unfolded();

    act(() => within(region).getByRole('button', { name: 'Analyse' }).click());
    const dialog = await screen.findByRole('dialog', { name: 'Analyse your whole inbox' });
    const fresh = await within(dialog).findByRole('button', {
      name: /^The e-mails not analysed yet/,
    });
    expect(fresh).toHaveAttribute('aria-pressed', 'true');
    expect(fresh).toHaveTextContent(
      '120 e-mails of your inbox are not analysed yet. About €0.0018.'
    );
    expect(within(dialog).getByText(/Only the 1,000 newest e-mails/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalledWith(
      '/mail-analysis/whole-inbox',
      expect.anything(),
      undefined
    );

    act(() => within(dialog).getByRole('button', { name: 'Analyse them' }).click());

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/mail-analysis/whole-inbox',
        { again: false },
        undefined
      )
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('analyses everything again on request, saying what it covers and what stays out', async () => {
    const region = await unfolded();

    act(() => within(region).getByRole('button', { name: 'Analyse' }).click());
    const dialog = await screen.findByRole('dialog');
    const again = await within(dialog).findByRole('button', { name: /^Analyse everything again/ });
    expect(again).toHaveTextContent('160 e-mails, 40 of them analysed already. About €0.0024.');
    act(() => again.click());

    expect(again).toHaveAttribute('aria-pressed', 'true');
    expect(
      within(dialog).getByText(/Mails you removed, senders you called unneeded/)
    ).toBeVisible();
    const confirm = within(dialog)
      .getAllByRole('button', { name: 'Analyse everything again' })
      .find(button => button !== again);
    act(() => confirm?.click());

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/mail-analysis/whole-inbox',
        { again: true },
        undefined
      )
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        'Your inbox is being analysed again: each analysis is replaced as it lands.'
      )
    );
  });

  it('has no settings door of its own: its switches are the application settings’', async () => {
    const region = await unfolded();

    expect(within(region).queryByRole('button', { name: /settings/i })).toBeNull();
  });

  it('says in one line an analysis turned off in the settings, and turns it on again', async () => {
    panel = { ...panel, enabled: false };
    await shown();

    expect(await screen.findByText('Inbox analysis is off.')).toBeInTheDocument();
    panel = { ...panel, enabled: true };
    act(() => screen.getByRole('button', { name: 'Turn on' }).click());

    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith(
        '/mail-analysis/settings',
        { enabled: true },
        undefined
      )
    );
  });

  it('asks nothing when the whole inbox holds no mail to analyse', async () => {
    estimate = { ...estimate, mails: 0, analysed: 0 };
    const region = await unfolded();

    act(() => within(region).getByRole('button', { name: 'Analyse' }).click());
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText(/Every e-mail of your inbox is already analysed\./);
    const confirm = within(dialog)
      .getAllByRole('button', { name: 'Analyse everything again' })
      .at(-1);
    expect(confirm).toHaveAttribute('aria-disabled', 'true');

    act(() => confirm?.click());
    expect(api.post).not.toHaveBeenCalledWith(
      '/mail-analysis/whole-inbox',
      expect.anything(),
      undefined
    );
  });

  describe('stopping the analysis under way', () => {
    it('stops an analysis at work, then says what waits and resumes it', async () => {
      // Owner, 2026-11-24: a launched analysis can be stopped before its end.
      panel = {
        ...panel,
        under_way: 2,
        rows: [
          ...panel.rows,
          mailAnalysisRowFixture({ id: 'p1', category: null, status: 'pending', summary: '' }),
        ],
      };
      const region = await unfolded();

      act(() => within(region).getByRole('button', { name: 'Stop' }).click());
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/mail-analysis/stop', undefined, undefined)
      );
      await waitFor(() =>
        expect(toast.success).toHaveBeenCalledWith(
          'The analysis stops once the mails it is on are done.'
        )
      );

      panel = { ...panel, stopped: true };
      act(() => useMailAnalysisSignalStore.getState().requestRefresh());
      expect(await within(region).findByText('Analysis stopped · 2 waiting')).toBeInTheDocument();
      expect(within(region).queryByRole('button', { name: 'Stop' })).toBeNull();
      expect(within(region).getAllByText('Waiting').length).toBeGreaterThan(0);
      // Its words say it waits too: « being analysed » would be untrue while nothing is.
      expect(within(region).getByText('Waits until the analysis is resumed.')).toBeInTheDocument();
      expect(within(region).queryByText('Being analysed…')).toBeNull();

      act(() => within(region).getByRole('button', { name: 'Resume' }).click());
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/mail-analysis/resume', undefined, undefined)
      );
    });

    it('says a mail analysed again waits, once the analysis is stopped', async () => {
      const again = mailAnalysisRowFixture({
        id: 'again',
        category: 'information',
        status: 'pending',
        summary: 'Your parcel arrives on Friday.',
      });
      panel = { ...panel, under_way: 1, rows: [again] };
      const region = await unfolded();
      expect(within(region).getByText('Being analysed again')).toBeInTheDocument();

      panel = { ...panel, stopped: true };
      act(() => useMailAnalysisSignalStore.getState().requestRefresh());

      expect(await within(region).findByText('Waiting to be analysed again')).toBeInTheDocument();
      expect(within(region).queryByText('Being analysed again')).toBeNull();
    });

    it('offers no resume while the operator has the analysis off, and no stop when idle', async () => {
      panel = { ...panel, stopped: true, under_way: 1 };
      const region = await unfolded({ actsOpen: false });

      expect(await within(region).findByText('Analysis stopped · 1 waiting')).toBeInTheDocument();
      expect(within(region).queryByRole('button', { name: 'Resume' })).toBeNull();
    });

    it('says a stopped analysis on the folded bar', async () => {
      panel = {
        ...panel,
        stopped: true,
        counts: mailAnalysisCountsFixture({ urgent: 1 }, { pending: 3 }),
      };
      await shown();

      expect(
        await screen.findByRole('button', {
          name: /^LIA, inbox analysis: 1 urgent, 3 waiting, and analysis stopped\./,
        })
      ).toBeInTheDocument();
    });
  });

  describe('classing a mail', () => {
    it('classes a mail as the person says, and its sender when asked', async () => {
      const region = await unfolded();

      act(() =>
        within(region)
          .getByRole('button', { name: 'Urgent: class the e-mail from Claire Martin' })
          .click()
      );
      const dialog = await screen.findByRole('dialog', { name: 'Class this e-mail' });
      const urgent = within(dialog).getByRole('button', { name: 'Urgent' });
      expect(urgent).toHaveAttribute('aria-current', 'true');
      act(() => within(dialog).getByRole('button', { name: 'Important' }).click());
      act(() => within(dialog).getByRole('switch', { name: 'Always for Claire Martin' }).click());
      act(() => within(dialog).getByRole('button', { name: 'Class' }).click());

      await waitFor(() =>
        expect(api.put).toHaveBeenCalledWith(
          '/mail-analysis/items/urgent/category',
          { category: 'important', remember: true },
          undefined
        )
      );
      await waitFor(() =>
        expect(toast.success).toHaveBeenCalledWith(
          'The e-mails of Claire Martin are classed as Important.'
        )
      );
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    });

    it('offers the same classing among the row’s own actions', async () => {
      // The category was the only button that classed a mail, and the person did not find it
      // (owner, 2026-11-25): the row's actions say it too, and open the one dialog.
      const region = await unfolded();

      act(() =>
        within(region)
          .getByRole('button', {
            name: 'Class the e-mail from Claire Martin, or all the e-mails of this sender',
          })
          .click()
      );

      const dialog = await screen.findByRole('dialog', { name: 'Class this e-mail' });
      expect(
        within(dialog).getByRole('switch', { name: 'Always for Claire Martin' })
      ).toBeVisible();
    });

    it('names that action in French too', async () => {
      words.language = 'fr';
      await shown();
      const bar = await screen.findByRole('button', { name: /^LIA, analyse de ta boîte/ });
      act(() => bar.click());
      const region = await screen.findByRole('region', { name: 'LIA, analyse de ta boîte' });

      expect(
        within(region).getByRole('button', {
          name: "Classer l'e-mail de Claire Martin, ou tous les e-mails de cet expéditeur",
        })
      ).toBeVisible();
    });
  });

  describe('the unneeded section', () => {
    beforeEach(() => {
      const noise = (id: string, sender: string) =>
        mailAnalysisRowFixture({
          id,
          message_id: `m-${id}`,
          category: 'noise',
          nature: 'noise',
          priority: 'normal',
          sender_name: sender,
          summary: 'A newsletter.',
          proposals: [],
        });
      panel = mailAnalysisPanelFixture({
        rows: [noise('n1', 'Home & Style'), noise('n2', 'CineClub')],
        counts: mailAnalysisCountsFixture({ noise: 5 }),
      });
    });

    it.each([
      ['a table', true],
      ['cards', false],
    ])('removes every unneeded mail shown in one act, asked first, in %s', async (_, wide) => {
      desktop.value = wide;
      const region = await unfolded();

      act(() => within(region).getByRole('button', { name: 'Remove these 2' }).click());
      const question = await screen.findByRole('alertdialog', {
        name: 'Remove these 2 e-mails from the analysis?',
      });
      expect(api.post).not.toHaveBeenCalledWith(
        '/mail-analysis/items/dismiss',
        expect.anything(),
        undefined
      );
      act(() => within(question).getByRole('button', { name: 'Remove' }).click());

      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith(
          '/mail-analysis/items/dismiss',
          { row_ids: ['n1', 'n2'] },
          undefined
        )
      );
    });

    it.each([
      ['a table', true],
      ['cards', false],
    ])('folds its section and unfolds it, in %s', async (_, wide) => {
      desktop.value = wide;
      const region = await unfolded();
      expect(within(region).getByText('Home & Style')).toBeInTheDocument();

      act(() => within(region).getByRole('button', { name: 'Fold Unneeded' }).click());

      expect(within(region).queryByText('Home & Style')).toBeNull();
      const unfold = within(region).getByRole('button', { name: 'Unfold Unneeded' });
      expect(unfold).toHaveAttribute('aria-expanded', 'false');
      act(() => unfold.click());
      expect(within(region).getByText('Home & Style')).toBeInTheDocument();
    });

    it('deletes every unneeded mail shown through the Tools’ trash, asked first', async () => {
      const region = await unfolded();

      act(() => within(region).getByRole('button', { name: 'Delete these 2' }).click());
      const question = await screen.findByRole('alertdialog', {
        name: 'Delete these 2 e-mails?',
      });
      act(() => within(question).getByRole('button', { name: 'Delete' }).click());

      const before = panelReads();
      await waitFor(() => expect(trashMail).toHaveBeenCalledWith(['m-n1', 'm-n2']));
      await waitFor(() => expect(panelReads()).toBeGreaterThan(before));
      expect(itemPosts()).toEqual([]);
    });

    it('asks a list to stop in one click, the dialog being the question', async () => {
      reads['/workbench/mail/message/unsubscribe'] = () =>
        Promise.resolve({ web_url: 'https://list.example/out', mail_to: null, one_click: true });
      const region = await unfolded();

      act(() =>
        within(region).getByRole('button', { name: 'Unsubscribe from Home & Style' }).click()
      );
      const dialog = await screen.findByRole('dialog', {
        name: 'Unsubscribe from Home & Style',
      });
      await within(dialog).findByText(/LIA asks the sender to stop/);
      act(() => within(dialog).getByRole('button', { name: 'Unsubscribe' }).click());

      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith(
          '/workbench/mail/unsubscribe',
          { message_id: 'm-n1' },
          undefined
        )
      );
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Unsubscribe request sent'));
    });

    it('offers the list’s page, or the message it asks for, when it names no one click', async () => {
      reads['/workbench/mail/message/unsubscribe'] = () =>
        Promise.resolve({ web_url: 'https://list.example/out', mail_to: null, one_click: false });
      const region = await unfolded();

      act(() =>
        within(region).getByRole('button', { name: 'Unsubscribe from Home & Style' }).click()
      );
      let dialog = await screen.findByRole('dialog');
      const page = await within(dialog).findByRole('link', { name: 'Open its page' });
      expect(page).toHaveAttribute('href', 'https://list.example/out');
      expect(page).toHaveAttribute('target', '_blank');
      act(() =>
        within(dialog)
          .getByRole('button', { name: /cancel/i })
          .click()
      );
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

      reads['/workbench/mail/message/unsubscribe'] = () =>
        Promise.resolve({
          web_url: null,
          mail_to: 'leave@list.example?subject=unsubscribe',
          one_click: false,
        });
      act(() => within(region).getByRole('button', { name: 'Unsubscribe from CineClub' }).click());
      dialog = await screen.findByRole('dialog');
      act(() => within(dialog).getByRole('button', { name: 'Write the e-mail' }).click());

      expect(gestures.compose).toHaveBeenCalledWith({
        kind: 'new',
        to: 'leave@list.example',
        subject: 'unsubscribe',
        body: '',
      });
      expect(api.post).not.toHaveBeenCalledWith(
        '/workbench/mail/unsubscribe',
        expect.anything(),
        undefined
      );
    });

    it('does nothing when the question is answered no', async () => {
      const region = await unfolded();

      act(() => within(region).getByRole('button', { name: 'Delete these 2' }).click());
      const question = await screen.findByRole('alertdialog');
      act(() =>
        within(question)
          .getByRole('button', { name: /cancel/i })
          .click()
      );

      await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
      expect(trashMail).not.toHaveBeenCalled();
    });
  });

  describe('what a mail brings', () => {
    const DINNER: MailItem = {
      kind: 'event',
      title: 'Dinner at the Martins’',
      day: '2026-12-05',
      at: null,
      place: '',
      person: 'Paul Martin',
    };
    const FLOWERS: MailItem = {
      kind: 'task',
      title: 'Buy flowers',
      day: '2026-12-05',
      at: null,
      place: '',
      person: '',
    };

    beforeEach(() => {
      panel = mailAnalysisPanelFixture({
        rows: [
          mailAnalysisRowFixture({
            id: 'invite',
            message_id: 'm-invite',
            category: 'action',
            subject: 'Evening at the Martins’',
            summary: INVITE_SUMMARY,
            items: [DINNER, FLOWERS],
            proposals: [
              { kind: 'event_create', record: null, item: DINNER },
              { kind: 'task_create', record: null, item: FLOWERS },
              { kind: 'reply', record: null, item: null },
            ],
          }),
        ],
        counts: mailAnalysisCountsFixture({ action: 1 }),
      });
    });

    async function proposals() {
      const region = await unfolded();
      return within(region).findByRole('group', { name: 'What LIA proposes' });
    }

    /** What a form made from the invitation keeps: never a link (owner, 2026-11-25). */
    const SOURCE = { message_id: 'm-invite' };

    it('proposes each thing by what it is and when, whatever the mail’s category', async () => {
      const group = await proposals();

      const dinner = within(group).getByRole('button', {
        name: /^Add “Dinner at the Martins’” to the calendar, Sat/,
      });
      expect(dinner).toHaveTextContent(/^Dinner at the Martins’ · Sat/);
      expect(
        within(group).getByRole('button', { name: /^Create the task “Buy flowers”, due Sat/ })
      ).toBeInTheDocument();
      expect(within(group).getByRole('button', { name: 'Reply to Claire Martin' })).toBeVisible();
      expect(gestures.go).not.toHaveBeenCalled();
    });

    it('opens the appointment on the address of the one contact the name finds', async () => {
      reads['/workbench/contacts'] = () =>
        Promise.resolve({ items: [{ id: 'c-1', name: 'Paul Martin' }], next_page_token: null });
      reads['/workbench/contacts/contact'] = () =>
        Promise.resolve({
          id: 'c-1',
          name: 'Paul Martin',
          addresses: [{ formatted: '12 rue des Lilas\n69003 Lyon', type: 'home' }],
        });
      const group = await proposals();

      act(() =>
        within(group)
          .getByRole('button', { name: /^Add “Dinner/ })
          .click()
      );

      await waitFor(() => expect(gestures.go).toHaveBeenCalledTimes(1));
      expect(api.get).toHaveBeenCalledWith('/workbench/contacts', { params: { q: 'Paul Martin' } });
      expect(gestures.go).toHaveBeenCalledWith({
        kind: 'event',
        summary: 'Dinner at the Martins’',
        description: INVITE_SUMMARY,
        source: SOURCE,
        proposal: expect.objectContaining({
          start_date: '2026-12-05',
          start_time: null,
          location: '12 rue des Lilas, 69003 Lyon',
        }),
      });
    });

    it('guesses no place when the name finds several contacts, or none', async () => {
      reads['/workbench/contacts'] = () =>
        Promise.resolve({
          items: [
            { id: 'c-1', name: 'Paul Martin' },
            { id: 'c-2', name: 'Paula Martin' },
          ],
          next_page_token: null,
        });
      const group = await proposals();

      act(() =>
        within(group)
          .getByRole('button', { name: /^Add “Dinner/ })
          .click()
      );

      await waitFor(() => expect(gestures.go).toHaveBeenCalledTimes(1));
      expect(gestures.go.mock.calls[0][0]).toMatchObject({ proposal: { location: '' } });
      expect(api.get).not.toHaveBeenCalledWith('/workbench/contacts/contact', expect.anything());
    });

    it('says an address it could not read, and opens the form all the same', async () => {
      reads['/workbench/contacts'] = () => Promise.reject(new Error('provider unavailable'));
      const group = await proposals();

      act(() =>
        within(group)
          .getByRole('button', { name: /^Add “Dinner/ })
          .click()
      );

      await waitFor(() => expect(gestures.go).toHaveBeenCalledTimes(1));
      expect(toast.warning).toHaveBeenCalledWith(
        'The address of Paul Martin could not be read: the place is left empty.'
      );
    });

    it('opens the task due on its day, the mail kept as its source', async () => {
      const group = await proposals();

      act(() =>
        within(group)
          .getByRole('button', { name: /^Create the task/ })
          .click()
      );

      await waitFor(() =>
        expect(gestures.go).toHaveBeenCalledWith({
          kind: 'task',
          title: 'Buy flowers',
          notes: INVITE_SUMMARY,
          due: '2026-12-05',
          source: SOURCE,
        })
      );
    });

    it('answers in the composer on the mail read whole, and says a mail it could not read', async () => {
      const message = { id: 'm-invite', subject: 'Evening at the Martins’' };
      reads['/workbench/mail/message'] = () => Promise.resolve(message);
      const group = await proposals();

      act(() => within(group).getByRole('button', { name: 'Reply to Claire Martin' }).click());

      await waitFor(() => expect(gestures.reply).toHaveBeenCalledWith(message));
      expect(api.get).toHaveBeenCalledWith('/workbench/mail/message', {
        params: { id: 'm-invite' },
      });

      reads['/workbench/mail/message'] = () => Promise.reject(new Error('gone'));
      act(() => within(group).getByRole('button', { name: 'Reply to Claire Martin' }).click());

      await waitFor(() =>
        expect(toast.error).toHaveBeenCalledWith('This e-mail could not be read: open it to reply.')
      );
      expect(gestures.reply).toHaveBeenCalledTimes(1);
    });

    it('offers no form whose tool is not ready', async () => {
      gestures.offers.mockImplementation(kind => kind !== 'event');
      const group = await proposals();

      expect(within(group).queryByRole('button', { name: /^Add “Dinner/ })).toBeNull();
      expect(within(group).getByRole('button', { name: /^Create the task/ })).toBeInTheDocument();
    });

    it('opens a listed record the mail changes where it lives', async () => {
      panel = mailAnalysisPanelFixture({
        rows: [
          mailAnalysisRowFixture({
            proposals: [
              {
                kind: 'event_update',
                item: null,
                record: {
                  kind: 'event',
                  target: 'evt-1',
                  container: 'cal-main',
                  title: 'Budget meeting',
                  when: '2026-11-26 14:00–15:00',
                },
              },
            ],
          }),
        ],
      });
      const group = await proposals();

      const change = within(group).getByRole('link', { name: 'Change “Budget meeting”…' });
      expect(change).toHaveAttribute(
        'href',
        '/en/dashboard/tools/calendar?day=2026-11-26&cal=cal-main&event=evt-1'
      );
      expect(change).toHaveAttribute('title', 'Opens it in the calendar');

      // The mail is offered as the source of the change the person may save there.
      act(() => change.click());
      expect(gestures.offerChange).toHaveBeenCalledWith(
        { kind: 'event', container: 'cal-main', id: 'evt-1' },
        { message_id: 'm-1' }
      );
    });
  });
});
