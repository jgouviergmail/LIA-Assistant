/**
 * The Operations section of the administration (ADR-408).
 *
 * What the section owes an administrator before any host is asked: whether
 * operations exist on this deployment at all (switched off is said, not shown
 * as a failure); what is wrong with the hosts' declaration, by its code and the
 * names of the fields at fault; and what waits — open runs, outcomes nobody was
 * told. Then its three parts, wired so that an act in one is read by the others.
 */
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { UseOperationsOverviewReturn } from '@/hooks/useAdminOperations';
import type { OperationsOverview, OperationsServer } from '@/lib/operations';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) => {
      if (!options) return key;
      const facts = Object.entries(options)
        .filter(([name]) => name !== 'defaultValue')
        .map(([name, value]) => `${name}=${String(value)}`);
      return facts.length > 0 ? `${key}#${facts.join(',')}` : key;
    },
  }),
}));

vi.mock('@/components/settings/SettingsSection', () => ({
  SettingsSection: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Asia/Tokyo' } }) }));

const overviewHook = vi.fn<() => UseOperationsOverviewReturn>();
vi.mock('@/hooks/useAdminOperations', () => ({
  useOperationsOverview: () => overviewHook(),
}));

/** What each part was last given: the section's wiring is what is under test here. */
const parts = vi.hoisted(() => ({
  credential: null as null | { onChanged: () => void; readerZone: string },
  hosts: [] as { server: { name: string }; waitSeconds: number; onActed: () => void }[],
  journal: null as null | { revision: number; onClosed: () => void },
}));
vi.mock('@/components/settings/operations/OperationsCredential', () => ({
  OperationsCredential: (props: { onChanged: () => void; readerZone: string }) => {
    parts.credential = props;
    return <div data-testid="credential" />;
  },
}));
vi.mock('@/components/settings/operations/OperationsHost', () => ({
  OperationsHost: (props: {
    server: OperationsServer;
    waitSeconds: number;
    onActed: () => void;
  }) => {
    parts.hosts.push(props);
    return <li data-testid={`host-${props.server.name}`} />;
  },
}));
vi.mock('@/components/settings/operations/OperationsJournal', () => ({
  OperationsJournal: (props: { revision: number; onClosed: () => void }) => {
    parts.journal = props;
    return <div data-testid="journal">{`revision=${props.revision}`}</div>;
  },
}));

import AdminOperationsSection from '@/components/settings/AdminOperationsSection';

const KEYS = 'settings.admin.operations';

function overview(over: Partial<OperationsOverview> = {}): OperationsOverview {
  return {
    servers: [
      { name: 'prod', description: 'The production host.', transport: 'ssh' },
      { name: 'staging', description: '', transport: 'ssh' },
    ],
    declaration_defect: null,
    defect_fields: [],
    credential: {
      configured: true,
      kind: 'oauth_token',
      source: 'database',
      usable: true,
      updated_at: '2026-12-08T06:30:00Z',
    },
    credential_rule: { min_chars: 16, max_chars: 4096, pattern: '[A-Za-z0-9._~+/=-]+' },
    waiting: { open: 0, oldest_open_seconds: 0, untold: 0 },
    host_act_wait_seconds: 80,
    ...over,
  };
}

function read(over: Partial<UseOperationsOverviewReturn> = {}): UseOperationsOverviewReturn {
  return {
    overview: overview(),
    off: false,
    failed: false,
    loading: false,
    refreshing: false,
    refetch: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

describe('AdminOperationsSection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    parts.credential = null;
    parts.hosts = [];
    parts.journal = null;
    overviewHook.mockReturnValue(read());
  });

  it('draws its shape on a first load and announces it once', () => {
    overviewHook.mockReturnValue(read({ overview: undefined, loading: true }));
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getAllByRole('status')).toHaveLength(1);
    expect(screen.queryByTestId('credential')).toBeNull();
  });

  it('says operations are switched off on this deployment — not a failure, and nothing else', () => {
    overviewHook.mockReturnValue(read({ overview: undefined, off: true }));
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.off`)).toBeVisible();
    expect(screen.queryByText(`${KEYS}.load_error`)).toBeNull();
    expect(screen.queryByTestId('credential')).toBeNull();
    expect(screen.queryByTestId('journal')).toBeNull();
  });

  it('says a read that failed, with a way to read again', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    overviewHook.mockReturnValue(read({ overview: undefined, failed: true, refetch }));
    const user = userEvent.setup();
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.load_error`)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('keeps what is on screen when a re-read fails, and says it failed', () => {
    overviewHook.mockReturnValue(read({ failed: true }));
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.load_error`)).toBeVisible();
    expect(screen.getByTestId('credential')).toBeInTheDocument();
    expect(screen.getByTestId('journal')).toBeInTheDocument();
  });

  it('shows the credential, one card per declared host, and the journal', () => {
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.intro`)).toBeVisible();
    expect(screen.getByTestId('credential')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: `${KEYS}.hosts.title` })).toBeInTheDocument();
    expect(screen.getByTestId('host-prod')).toBeInTheDocument();
    expect(screen.getByTestId('host-staging')).toBeInTheDocument();
    // Each card waits for an act as long as the API says it may take.
    expect(parts.hosts.map(host => host.waitSeconds)).toEqual([80, 80]);
    expect(parts.credential?.readerZone).toBe('Asia/Tokyo');
    expect(screen.getByTestId('journal')).toHaveTextContent('revision=0');
  });

  it('says a declaration set aside by its code and the names of the fields at fault', () => {
    overviewHook.mockReturnValue(
      read({
        overview: overview({
          servers: [],
          declaration_defect: 'invalid_entry',
          defect_fields: ['host', 'username'],
        }),
      })
    );
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.declaration.defects.invalid_entry`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.declaration.fields#fields=host, username`)).toBeVisible();
    // Not « no host declared »: hosts ARE declared, and wrongly.
    expect(screen.queryByText(`${KEYS}.hosts.none`)).toBeNull();
  });

  it('says that no host is declared, with the way to declare one', () => {
    overviewHook.mockReturnValue(read({ overview: overview({ servers: [] }) }));
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.hosts.none`)).toBeVisible();
    expect(screen.queryByRole('list', { name: `${KEYS}.hosts.title` })).toBeNull();
  });

  it('says what waits — and nothing when nothing does', () => {
    const { unmount } = render(<AdminOperationsSection lng="en" />);
    expect(screen.queryByText(new RegExp(`${KEYS}\\.waiting\\.`))).toBeNull();
    unmount();

    overviewHook.mockReturnValue(
      read({ overview: overview({ waiting: { open: 2, oldest_open_seconds: 4000, untold: 1 } }) })
    );
    render(<AdminOperationsSection lng="en" />);

    expect(screen.getByText(`${KEYS}.waiting.open#count=2`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.waiting.untold#count=1`)).toBeVisible();
  });

  it('reads the overview again when the credential changes', () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    overviewHook.mockReturnValue(read({ refetch }));
    render(<AdminOperationsSection lng="en" />);

    act(() => parts.credential?.onChanged());

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('has the journal and the counts read again after an act on a host', () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    overviewHook.mockReturnValue(read({ refetch }));
    render(<AdminOperationsSection lng="en" />);

    act(() => parts.hosts[0].onActed());

    expect(screen.getByTestId('journal')).toHaveTextContent('revision=1');
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('has the counts read again after a decision on a run', () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    overviewHook.mockReturnValue(read({ refetch }));
    render(<AdminOperationsSection lng="en" />);

    act(() => parts.journal?.onClosed());

    expect(refetch).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('journal')).toHaveTextContent('revision=1');
  });
});
