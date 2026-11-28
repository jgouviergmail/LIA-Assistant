/**
 * The inbox analysis in the settings (L10c, 2026-11-25), through the real hooks and query
 * layer: only the HTTP client is replaced, so every assertion follows a request the server
 * would really receive and an answer it would really give.
 *
 * The section exists where the deployment mounts the analysis; it reads the person's switches
 * without the panel — the mailbox is never opened (`/mail-analysis` is never read) —; a switch
 * saves through the panel's own act and is read again in place; the operator's switch off is
 * said beforehand and the record kept, a refused turning-on said in the Tools' words; a failed
 * first read offers to read again; the senders the person classed are the dialog's own list; a
 * link opens the Tools' mailbox.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { toolHref } from '@/lib/workbench/search';
import type { MailAnalysisRule, MailAnalysisSettings as Switches } from '@/types/mail-analysis';

const http = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return {
    ...original,
    default: { ...original.default, get: http.get, patch: http.patch, delete: http.del },
  };
});

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock('sonner', () => ({ toast }));

const account = vi.hoisted(() => ({ id: 'owner-1' }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: account.id } }) }));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, params?: { sender?: string }) =>
      params?.sender ? `${key}:${params.sender}` : key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { MailAnalysisSettings } from '../MailAnalysisSettings';

const ENABLED = 'workbench.mail.analysis.setting_enabled';
const DOCUMENT = 'workbench.mail.analysis.setting_attachment';

function switches(overrides: Partial<Switches> = {}): Switches {
  return { available: true, enabled: false, attachment_text_enabled: true, ...overrides };
}

const RULE: MailAnalysisRule = {
  id: 'rule-1',
  sender_address: 'news@example.com',
  category: 'noise',
  created_at: '2026-11-24T08:00:00Z',
};

interface Serve {
  mounted?: boolean;
  answers?: readonly (Switches | Error)[];
  rules?: readonly MailAnalysisRule[];
}

/** The HTTP client answering the app configuration, the switches (in turn) and the rules. */
function serve({ mounted = true, answers = [switches()], rules = [] }: Serve = {}) {
  let read = 0;
  http.get.mockImplementation(async (path: string) => {
    if (path === '/config') return { features: { mail_analysis_enabled: mounted } };
    if (path === '/mail-analysis/settings') {
      const answer = answers[Math.min(read, answers.length - 1)];
      read += 1;
      if (answer instanceof Error) throw answer;
      return answer;
    }
    if (path === '/mail-analysis/rules') return rules;
    throw new Error(`unexpected read ${path}`);
  });
}

const paths = () => http.get.mock.calls.map(call => call[0]);

function renderSection() {
  return renderWithProviders(<MailAnalysisSettings lng="fr" />);
}

beforeEach(() => {
  account.id = 'owner-1';
  for (const mock of Object.values(http)) mock.mockReset();
  toast.success.mockReset();
  toast.error.mockReset();
});

describe('where the section exists', () => {
  it('is absent, and reads nothing of its own, where the deployment mounts no analysis', async () => {
    serve({ mounted: false });
    const { container } = renderSection();

    await waitFor(() => expect(paths()).toContain('/config'));
    expect(container).toBeEmptyDOMElement();
    expect(paths()).not.toContain('/mail-analysis/settings');
  });

  it("shows the person's two switches without opening the mailbox", async () => {
    serve({ answers: [switches({ enabled: true, attachment_text_enabled: false })] });
    renderSection();

    expect(await screen.findByRole('switch', { name: ENABLED })).toBeChecked();
    expect(screen.getByRole('switch', { name: DOCUMENT })).not.toBeChecked();
    // The panel's reading opens the mailbox: the settings never ask it.
    expect(paths()).not.toContain('/mail-analysis');
  });

  it('lists the senders the person classed, as the dialog does', async () => {
    serve({ rules: [RULE] });
    renderSection();

    expect(await screen.findByText('news@example.com')).toBeVisible();
    expect(
      screen.getByRole('button', {
        name: 'workbench.mail.analysis.rules.forget_name:news@example.com',
      })
    ).toBeVisible();
  });

  it("opens the analysis where its mails are shown: the Tools' mailbox", async () => {
    serve();
    renderSection();

    expect(
      await screen.findByRole('link', { name: 'settings.mail_analysis.open' })
    ).toHaveAttribute('href', toolHref('mail', 'fr'));
  });

  it('offers to read again after a failed first read, and shows what the second read brings', async () => {
    serve({ answers: [new ApiError('boom', 500), switches({ enabled: true })] });
    renderSection();

    fireEvent.click(await screen.findByRole('button', { name: 'common.retry' }));
    expect(await screen.findByRole('switch', { name: ENABLED })).toBeChecked();
  });

  it('keeps the pressed Retry busy while it reads, reads once, then hands the keyboard on', async () => {
    // The first read fails; the retry's read waits for the test to land it.
    let land: (answer: Switches) => void = () => {};
    let read = 0;
    http.get.mockImplementation(async (path: string) => {
      if (path === '/config') return { features: { mail_analysis_enabled: true } };
      if (path === '/mail-analysis/rules') return [];
      if (path !== '/mail-analysis/settings') throw new Error(`unexpected read ${path}`);
      read += 1;
      if (read === 1) throw new ApiError('boom', 500);
      return new Promise<Switches>(resolve => {
        land = resolve;
      });
    });
    const { user } = renderSection();
    const retry = await screen.findByRole('button', { name: 'common.retry' });

    await user.click(retry);
    await waitFor(() => expect(retry).toHaveAttribute('aria-busy', 'true'));
    await user.click(retry);

    expect(paths().filter(path => path === '/mail-analysis/settings')).toHaveLength(2);
    expect(retry).toHaveFocus();

    await act(async () => land(switches({ enabled: true })));

    expect(await screen.findByRole('switch', { name: ENABLED })).toBeChecked();
    expect(screen.queryByRole('button', { name: 'common.retry' })).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
  });
});

describe('the acts', () => {
  it("turning the analysis on goes through the panel's act, then is read again in place", async () => {
    serve({ answers: [switches(), switches({ enabled: true })] });
    http.patch.mockResolvedValue(undefined);
    renderSection();

    const toggle = await screen.findByRole('switch', { name: ENABLED });
    fireEvent.click(toggle);

    await waitFor(() => expect(toggle).toBeChecked());
    expect(http.patch.mock.calls[0].slice(0, 2)).toEqual([
      '/mail-analysis/settings',
      { enabled: true },
    ]);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("the first document's switch sends its own field alone", async () => {
    serve({ answers: [switches(), switches({ attachment_text_enabled: false })] });
    http.patch.mockResolvedValue(undefined);
    renderSection();

    fireEvent.click(await screen.findByRole('switch', { name: DOCUMENT }));

    await waitFor(() => expect(screen.getByRole('switch', { name: DOCUMENT })).not.toBeChecked());
    expect(http.patch.mock.calls[0][1]).toEqual({ attachment_text_enabled: false });
  });

  it("says beforehand that the instance does not offer it, keeps the person's record, and says the refusal", async () => {
    serve({ answers: [switches({ available: false, enabled: false })] });
    http.patch.mockRejectedValue(new ApiError('capability disabled', 403));
    renderSection();

    expect(await screen.findByText('workbench.mail.analysis.unavailable')).toBeVisible();
    const toggle = screen.getByRole('switch', { name: ENABLED });
    fireEvent.click(toggle);

    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(toggle).not.toBeChecked();
    // Refused: nothing was read again, nothing pretends it changed.
    expect(paths().filter(path => path === '/mail-analysis/settings')).toHaveLength(1);
  });
});
