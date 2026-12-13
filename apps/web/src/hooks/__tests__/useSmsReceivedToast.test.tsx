import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import { isValidElement, type ReactNode } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { SmsMessage } from '@/types/sms';
interface NoticeOptions {
  id: string;
  description?: ReactNode;
  duration?: number;
  action: ReactNode;
}
const { push, info, dismiss, get, post, success, error } = vi.hoisted(() => ({
  push: vi.fn(),
  dismiss: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  post: vi.fn<(endpoint: string, body: unknown) => Promise<unknown>>(),
  info: vi.fn<(title: ReactNode, options: NoticeOptions) => void>(),
  get: vi.fn<
    (endpoint: string, config: { signal: AbortSignal; timeout: number }) => Promise<SmsMessage>
  >(),
}));
vi.mock('@/hooks/useLocalizedRouter', () => ({ useLocalizedRouter: () => ({ push }) }));
const { config } = vi.hoisted(() => ({ config: { current: {} as object } }));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.current }) }));
vi.mock('sonner', () => ({ toast: { info, dismiss, success, error } }));
vi.mock('@/lib/api-client', () => ({ default: { get, post } }));
import {
  SMS_NOTICE_DURATION_MS,
  SMS_NOTICE_READ_TIMEOUT_MS,
  useSmsReceivedToast,
} from '../useSmsReceivedToast';
import type { SmsReceivedSignal } from '@/lib/sms/notification';
const signal: SmsReceivedSignal = {
  type: 'sms_received',
  user_id: '11111111-1111-4111-8111-111111111111',
  message_id: '22222222-2222-4222-8222-222222222222',
  occurrence_id: '33333333-3333-4333-8333-333333333333',
};
const message: SmsMessage = {
  id: signal.message_id,
  direction: 'in',
  state: null,
  author: null,
  in_reply_to_id: null,
  error_code: null,
  sender: '+33600000000',
  display_name: 'Camille Martin',
  identity_source: 'contact',
  identity_state: 'resolved',
  relation_key: null,
  body: 'See you at 7?\nBring the keys.',
  received_at: '2026-10-21T15:00:00Z',
  date_kind: 'source',
  origin: 'sms',
};
/** A part of the notice, drawn: its text, or its row of actions. */
function drawn(node: ReactNode) {
  expect(isValidElement(node)).toBe(true);
  return render(<>{node}</>);
}
const COMMAND = '55555555-5555-4555-8555-555555555555';
const proposal = {
  command_id: COMMAND,
  operation_id: 'sms_messages.delete',
  content_digest: 'b'.repeat(64),
  after: {},
  expires_at: new Date(Date.now() + 600_000).toISOString(),
  before: {
    sms_messages_to_delete: {
      count: 1,
      all_messages: false,
      sender_id: null,
      from_ts: null,
      to_ts: null,
      message_ids: [signal.message_id],
    },
  },
};
const completed = { outcome: { success: true, committed: true, phase: 'committed' }, secret: null };
beforeEach(() => {
  vi.clearAllMocks();
  config.current = { features: { sms_enabled: true }, capabilities: { sms: { enabled: true } } };
});
it('shows nothing and reads nothing while the instance switched SMS off', async () => {
  config.current = { features: { sms_enabled: true }, capabilities: { sms: { enabled: false } } };
  get.mockResolvedValue(message);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await act(async () => {});
  expect(get).not.toHaveBeenCalled();
  expect(info).not.toHaveBeenCalled();
});
it('shows nothing and reads nothing once the person switched the SMS toast off (ADR-406)', async () => {
  get.mockResolvedValue(message);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current({ ...signal, toast: false }));
  await act(async () => {});
  expect(get).not.toHaveBeenCalled();
  expect(info).not.toHaveBeenCalled();
});
it('reads the announced message and shows its sender as the title and its text below', async () => {
  get.mockResolvedValue(message);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  expect(get).toHaveBeenCalledWith(
    `/sms/${signal.message_id}`,
    expect.objectContaining({ timeout: SMS_NOTICE_READ_TIMEOUT_MS })
  );
  const [title, options] = info.mock.calls[0];
  expect(title).toBe(message.display_name);
  drawn(options.description);
  expect(screen.getByText(/See you at 7\?/)).toBeInTheDocument();
  expect(options.duration).toBe(SMS_NOTICE_DURATION_MS);
  expect(options.id).toBe(`sms:${signal.occurrence_id}`);
  expect(push).not.toHaveBeenCalled();
  // Open stands on the notice's row of actions, and closes the notice it leaves.
  drawn(options.action);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.open' }));
  expect(push).toHaveBeenCalledWith(`/dashboard/sms?message=${signal.message_id}`);
  expect(dismiss).toHaveBeenCalledWith(`sms:${signal.occurrence_id}`);
});
it('offers its three actions on one row, outside its text: Open, Reply, Delete', async () => {
  get.mockResolvedValue(message);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  const [, options] = info.mock.calls[0];
  const text = drawn(options.description);
  expect(screen.queryByRole('button')).not.toBeInTheDocument();
  text.unmount();
  drawn(options.action);
  const actions = screen.getAllByRole('button');
  expect(actions.map(action => action.textContent)).toEqual([
    'sms.notice.open',
    'sms.notice.reply',
    'sms.notice.delete',
  ]);
  // One row holds the three, nothing between them.
  const row = actions[0].parentElement;
  expect(row).not.toBeNull();
  expect(actions.every(action => action.parentElement === row)).toBe(true);
});
it('answers from the notice: Reply opens the answer field', async () => {
  get.mockResolvedValue(message);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  drawn(info.mock.calls[0][1].action);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.reply' }));
  expect(push).toHaveBeenCalledWith(`/dashboard/sms?message=${signal.message_id}&reply=1`);
  expect(dismiss).toHaveBeenCalledWith(`sms:${signal.occurrence_id}`);
});
it('deletes that one message from the notice, through the two steps, and says so', async () => {
  get.mockResolvedValue(message);
  post.mockResolvedValueOnce(proposal).mockResolvedValueOnce(completed);
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  drawn(info.mock.calls[0][1].action);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.delete' }));
  await waitFor(() => expect(success).toHaveBeenCalledWith('sms.notice.deleted'));
  expect(post.mock.calls.map(([endpoint]) => endpoint)).toEqual([
    '/sms/commands',
    `/sms/commands/${COMMAND}/confirm`,
  ]);
  expect(dismiss).toHaveBeenCalledWith(`sms:${signal.occurrence_id}`);
});
it('says a deletion that did not happen, and keeps the notice', async () => {
  get.mockResolvedValue(message);
  post.mockRejectedValueOnce(new Error('403'));
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  drawn(info.mock.calls[0][1].action);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.delete' }));
  await waitFor(() => expect(error).toHaveBeenCalledWith('sms.notice.not_deleted'));
  expect(post).toHaveBeenCalledOnce();
  expect(dismiss).not.toHaveBeenCalled();
});
it('still announces a new SMS when the message cannot be read', async () => {
  get.mockRejectedValue(new Error('gone'));
  const { result } = renderHook(() => useSmsReceivedToast(signal.user_id));
  act(() => result.current(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  const [title, options] = info.mock.calls[0];
  expect(title).toBe('sms.new_received');
  expect(options.description).toBeUndefined();
  expect(options.duration).toBeUndefined();
  // Nothing was read, so nothing can be answered or erased from here: Open alone.
  drawn(options.action);
  expect(screen.getAllByRole('button').map(action => action.textContent)).toEqual([
    'sms.notice.open',
  ]);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.open' }));
  expect(push).toHaveBeenCalledWith(`/dashboard/sms?message=${signal.message_id}`);
});
it('aborts a read in flight and shows nothing after an account switch', async () => {
  let resolve: (value: SmsMessage) => void = () => undefined;
  get.mockReturnValue(new Promise<SmsMessage>(done => (resolve = done)));
  const { result, rerender } = renderHook(({ owner }) => useSmsReceivedToast(owner), {
    initialProps: { owner: signal.user_id },
  });
  act(() => result.current(signal));
  const { signal: read } = get.mock.calls[0][1];
  rerender({ owner: '44444444-4444-4444-8444-444444444444' });
  expect(read.aborted).toBe(true);
  await act(async () => resolve(message));
  expect(info).not.toHaveBeenCalled();
  expect(dismiss).toHaveBeenCalledWith(`sms:${signal.occurrence_id}`);
});
it('ignores late notices and stale clicks after an account switch', async () => {
  get.mockResolvedValue(message);
  const { result, rerender } = renderHook(({ owner }) => useSmsReceivedToast(owner), {
    initialProps: { owner: signal.user_id },
  });
  const old = result.current;
  act(() => old(signal));
  await waitFor(() => expect(info).toHaveBeenCalledOnce());
  const { action } = info.mock.calls[0][1];
  rerender({ owner: '44444444-4444-4444-8444-444444444444' });
  act(() => old(signal));
  drawn(action);
  fireEvent.click(screen.getByRole('button', { name: 'sms.notice.open' }));
  expect(get).toHaveBeenCalledOnce();
  expect(info).toHaveBeenCalledOnce();
  expect(push).not.toHaveBeenCalled();
  expect(dismiss).toHaveBeenCalledWith(`sms:${signal.occurrence_id}`);
});
