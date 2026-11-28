import { beforeEach, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, userEvent, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { CapabilityTransferDialog } from '../CapabilityTransferDialog';
import type { CapabilitySelection, CapabilityTransfer } from '@/lib/capability-sharing';

// A `t` that shows its interpolation, so the popup is seen naming what was
// shared with whom; one identity, as react-i18next memoizes it.
const i18n = vi.hoisted(() => ({
  t: (key: string, options?: Record<string, unknown>) =>
    options && Object.keys(options).length > 0
      ? `${key}(${Object.entries(options)
          .map(([name, value]) => `${name}=${String(value)}`)
          .join(',')})`
      : key,
  i18n: { language: 'fr' },
}));
vi.mock('react-i18next', () => ({ useTranslation: () => i18n }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  get: vi.fn(),
  recipients: {
    loading: false,
    error: null as Error | null,
    data: [
      {
        id: '33333333-3333-4333-8333-333333333333',
        peer_id: '44444444-aaaa-4aaa-8aaa-444444444444',
        status: 'accepted',
        peer_display_name: 'Alice',
      },
    ] as { id: string; peer_id: string; status: string; peer_display_name: string }[],
  },
  publish: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/hooks/useApplicationAccountQuery', () => ({
  useApplicationAccountQuery: () => mocks.recipients,
}));
vi.mock('@/lib/application-resources', () => ({
  publishApplicationResources: mocks.publish,
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get: mocks.get, post: mocks.post } };
});

const source: CapabilitySelection = {
  id: '11111111-1111-4111-8111-111111111111',
  kind: 'skill',
  name: 'Example',
};
function receipt(overrides: Partial<CapabilityTransfer> = {}): CapabilityTransfer {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    kind: 'skill',
    name: 'Example',
    status: 'preparing',
    digest: 'a'.repeat(64),
    files: [{ path: 'SKILL.md', size: 50 }],
    omitted: ['.env'],
    requires_credentials: true,
    created_at: '2026-10-18T12:00:00Z',
    transferred_at: null,
    components: [],
    error_code: null,
    ...overrides,
  };
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.recipients.loading = false;
  mocks.recipients.error = null;
  mocks.recipients.data = [
    {
      id: '33333333-3333-4333-8333-333333333333',
      peer_id: '44444444-aaaa-4aaa-8aaa-444444444444',
      status: 'accepted',
      peer_display_name: 'Alice',
    },
  ];
});

it('requires an explicit recipient, previews the inventory, then sends the bound digest', async () => {
  mocks.post
    .mockResolvedValueOnce(receipt())
    .mockResolvedValueOnce(
      receipt({ status: 'installed', transferred_at: '2026-10-18T12:00:01Z' })
    );
  const onClose = vi.fn();
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={onClose} />);
  expect(screen.getByRole('button', { name: 'settings.capability_share.preview' })).toBeDisabled();
  await user.click(screen.getByRole('radio', { name: 'Alice' }));
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));
  expect(await screen.findByText('SKILL.md')).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Example' })).toHaveFocus();
  expect(screen.getByText('.env')).toBeInTheDocument();
  expect(screen.getByText('settings.capability_share.credentials')).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.send' }));
  await screen.findByText('settings.capability_share.status.installed');
  expect(screen.getByRole('region', { name: 'Example' })).toHaveFocus();
  expect(mocks.post.mock.calls[1][1]).toEqual({ expected_digest: receipt().digest });
  // The confirmation popup says what was shared with whom, then the dialog closes.
  expect(toast.success).toHaveBeenCalledWith(
    'settings.capability_share.sent.skill(name=Example,recipient=Alice)',
    { description: 'settings.capability_share.status.installed' }
  );
  expect(onClose).toHaveBeenCalledOnce();
  expect(toast.error).not.toHaveBeenCalled();
  // The owner's own list is re-read: the card now lists Alice, and blocks her.
  expect(mocks.publish).toHaveBeenCalledWith('owner', new Set(['skills']));
});

it('announces a refused send in a popup and keeps the dialog open to retry', async () => {
  mocks.post
    .mockResolvedValueOnce(receipt())
    .mockRejectedValueOnce(
      new ApiError('Too Many Requests', 429, { detail: 'peers_capability_quota_reached' })
    );
  mocks.get.mockRejectedValueOnce(new ApiError('Not Found', 404));
  const onClose = vi.fn();
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={onClose} />);
  await user.click(screen.getByRole('radio', { name: 'Alice' }));
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));
  await user.click(await screen.findByRole('button', { name: 'settings.capability_share.send' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'settings.capability_share.errors.quota'
  );
  expect(toast.error).toHaveBeenCalledWith(
    'settings.capability_share.not_sent(name=Example,recipient=Alice)',
    { description: 'settings.capability_share.errors.quota' }
  );
  expect(toast.success).not.toHaveBeenCalled();
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole('button', { name: 'settings.capability_share.send' })).toBeVisible();
});

it('shows each partial component and retries the same receipt rather than preparing another copy', async () => {
  mocks.post
    .mockResolvedValueOnce(receipt())
    .mockResolvedValueOnce(
      receipt({
        status: 'partial',
        components: [
          {
            kind: 'skill',
            key: 'done',
            resource_id: '44444444-4444-4444-8444-444444444444',
            installed: true,
            error_code: null,
          },
          {
            kind: 'mcp',
            key: 'missing',
            resource_id: null,
            installed: false,
            error_code: 'peers_capability_component_failed',
          },
        ],
      })
    )
    .mockResolvedValueOnce(
      receipt({ status: 'installed', transferred_at: '2026-10-18T12:00:01Z' })
    );
  const onClose = vi.fn();
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={onClose} />);
  await user.click(screen.getByRole('radio', { name: 'Alice' }));
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));
  await user.click(await screen.findByRole('button', { name: 'settings.capability_share.send' }));
  expect(await screen.findByText('missing')).toBeInTheDocument();
  expect(toast.warning).toHaveBeenCalledWith(
    'settings.capability_share.incomplete(name=Example,recipient=Alice)',
    { description: 'settings.capability_share.status.partial' }
  );
  expect(onClose).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.retry' }));
  await screen.findByText('settings.capability_share.status.installed');
  expect(mocks.post.mock.calls[1][0]).toBe(mocks.post.mock.calls[2][0]);
  expect(mocks.post.mock.calls.filter(([path]) => path.endsWith('/preview'))).toHaveLength(1);
  expect(toast.success).toHaveBeenCalledOnce();
  expect(onClose).toHaveBeenCalledOnce();
});

it('distinguishes failed recipient loading from a genuine empty list', async () => {
  mocks.recipients.error = new Error('offline');
  mocks.recipients.data = [];
  const { rerender } = renderWithProviders(
    <CapabilityTransferDialog source={source} onClose={vi.fn()} />
  );
  expect(screen.getByRole('alert')).toHaveTextContent('settings.peers.recipients.load_error');
  expect(screen.queryByText(/^settings\.peers\.recipients\.no_connection/)).not.toBeInTheDocument();
  mocks.recipients.error = null;
  rerender(<CapabilityTransferDialog source={source} onClose={vi.fn()} />);
  await waitFor(() =>
    expect(screen.getByText(/^settings\.peers\.recipients\.no_connection/)).toBeInTheDocument()
  );
});

it('keeps the send control focused and prevents a second submit during a pending request', async () => {
  let settle: ((value: CapabilityTransfer) => void) | undefined;
  mocks.post.mockResolvedValueOnce(receipt()).mockImplementationOnce(
    () =>
      new Promise<CapabilityTransfer>(resolve => {
        settle = resolve;
      })
  );
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={vi.fn()} />);
  await user.click(screen.getByRole('radio', { name: 'Alice' }));
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));
  const send = await screen.findByRole('button', { name: 'settings.capability_share.send' });
  await user.click(send);
  expect(send).toHaveFocus();
  expect(send).not.toBeDisabled();
  expect(send).toHaveAttribute('aria-disabled', 'true');
  await user.keyboard('{Enter}');
  expect(mocks.post).toHaveBeenCalledTimes(2);
  settle?.(receipt({ status: 'partial' }));
  await screen.findByText('settings.capability_share.status.partial');
});

it('holds the recipient without blurring it while the preview is prepared', async () => {
  mocks.recipients.data = [
    ...mocks.recipients.data,
    {
      id: '66666666-6666-4666-8666-666666666666',
      peer_id: '77777777-7777-4777-8777-777777777777',
      status: 'accepted',
      peer_display_name: 'Bob',
    },
  ];
  let settle: ((value: CapabilityTransfer) => void) | undefined;
  mocks.post.mockImplementationOnce(
    () =>
      new Promise<CapabilityTransfer>(resolve => {
        settle = resolve;
      })
  );
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={vi.fn()} />);
  const alice = screen.getByRole('radio', { name: 'Alice' });
  await user.click(alice);

  // Asked by a click that moves no focus (Safari, an iPhone): the radio keeps it.
  fireEvent.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));

  const group = screen.getByRole('group', { name: 'settings.capability_share.recipient' });
  expect(group).not.toBeDisabled();
  expect(group).toHaveAttribute('aria-disabled', 'true');
  expect(alice).not.toBeDisabled();
  expect(alice).toHaveFocus();
  await user.click(screen.getByRole('radio', { name: 'Bob' }));
  expect(alice).toBeChecked();
  expect(screen.getByRole('radio', { name: 'Bob' })).not.toBeChecked();

  settle?.(receipt());
  expect(await screen.findByText('SKILL.md')).toBeInTheDocument();
  // The preview, not the wait, locks the recipient.
  expect(group).toBeDisabled();
});

it('never offers a connection the capability was already shared with', () => {
  mocks.recipients.data = [
    ...mocks.recipients.data,
    {
      id: '66666666-6666-4666-8666-666666666666',
      peer_id: '77777777-7777-4777-8777-777777777777',
      status: 'accepted',
      peer_display_name: 'Bob',
    },
  ];
  renderWithProviders(
    <CapabilityTransferDialog
      source={{ ...source, blockedRecipientIds: ['44444444-aaaa-4aaa-8aaa-444444444444'] }}
      onClose={vi.fn()}
    />
  );
  expect(screen.queryByRole('radio', { name: 'Alice' })).not.toBeInTheDocument();
  expect(screen.getByRole('radio', { name: 'Bob' })).toBeInTheDocument();
});

it('says so when every connection already received it, instead of claiming there is none', () => {
  renderWithProviders(
    <CapabilityTransferDialog
      source={{ ...source, blockedRecipientIds: ['44444444-aaaa-4aaa-8aaa-444444444444'] }}
      onClose={vi.fn()}
    />
  );
  expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  expect(screen.getByText('settings.capability_share.all_already_shared')).toBeInTheDocument();
  expect(screen.queryByText(/^settings\.peers\.recipients\.no_connection/)).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'settings.capability_share.preview' })).toBeDisabled();
});

it('names the refusal when the server finds the share already given', async () => {
  mocks.post.mockRejectedValueOnce(
    new ApiError('Conflict', 409, { detail: 'peers_capability_already_shared' })
  );
  const user = userEvent.setup();
  renderWithProviders(<CapabilityTransferDialog source={source} onClose={vi.fn()} />);
  await user.click(screen.getByRole('radio', { name: 'Alice' }));
  await user.click(screen.getByRole('button', { name: 'settings.capability_share.preview' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'settings.capability_share.errors.already_shared'
  );
  expect(mocks.publish).not.toHaveBeenCalled();
});
