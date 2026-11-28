/**
 * A received SMS's push (Task 12): its click opens the message, « Reply » opens the answer field,
 * « Delete » erases that one message through the page's own two-step command, with the person's
 * own session. Anything but an erasure that landed opens the message, where the page says what
 * happened. Run on the REAL worker file.
 */
import { describe, expect, it, vi } from 'vitest';

import { worker, type FetchAnswer } from './service-worker-harness';

const MESSAGE = '5f0c3a1e-2b4d-4c6e-8f9a-0b1c2d3e4f5a';
const COMMAND = '9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d';
const COMMANDS = 'https://api.lia.test/api/v1/sms/commands';
const URL_OPEN = `/en/dashboard/sms?message=${MESSAGE}`;

const smsData = (overrides: Record<string, string> = {}) => ({
  type: 'sms_received',
  occurrence_id: 'opaque-receipt',
  message_id: MESSAGE,
  user_id: 'owner',
  url: URL_OPEN,
  reply_url: `${URL_OPEN}&reply=1`,
  reply_label: 'Reply',
  delete_label: 'Delete',
  sms_commands_url: COMMANDS,
  ...overrides,
});

const push = (data: Record<string, string>) => ({
  data: {
    json: () => ({ notification: { title: 'New SMS', body: 'A new SMS is available.' }, data }),
    text: () => '',
  },
});

const click = (action: string | undefined, data = smsData()) => ({
  action,
  notification: { data, close: vi.fn() },
});

/** The proposal the commands route answers for the one message, then its completion. */
function commands(overrides: Record<string, unknown> = {}) {
  return async (url: string): Promise<FetchAnswer> => {
    if (url === COMMANDS)
      return {
        ok: true,
        json: async () => ({
          command_id: COMMAND,
          content_digest: 'digest',
          expires_at: new Date(Date.now() + 60_000).toISOString(),
          before: { sms_messages_to_delete: { message_ids: [MESSAGE] } },
          ...overrides,
        }),
      };
    if (url === `${COMMANDS}/${COMMAND}/confirm`)
      return {
        ok: true,
        json: async () => ({ outcome: { success: true, committed: true, phase: 'committed' } }),
      };
    return { ok: false, json: async () => null };
  };
}

describe('the push of a received SMS', () => {
  it('offers Reply and Delete in the words it carries; its click is Open', async () => {
    const app = worker();

    await app.emit('push', push(smsData()));

    expect(app.showNotification.mock.calls[0][1].actions).toEqual([
      { action: 'sms_reply', title: 'Reply' },
      { action: 'sms_delete', title: 'Delete' },
    ]);
  });

  it.each([
    'http://api.lia.test/api/v1/sms/commands',
    'https://api.lia.test/api/v1/sms/commands?x=1',
    'https://user:pw@api.lia.test/api/v1/sms/commands',
    'https://api.lia.test/api/v1/sms/other',
    'not a url',
  ])('offers no Delete toward an address that is not the commands route: %s', async url => {
    const app = worker();

    await app.emit('push', push(smsData({ sms_commands_url: url })));

    expect(app.showNotification.mock.calls[0][1].actions).toEqual([
      { action: 'sms_reply', title: 'Reply' },
    ]);
  });

  it('offers nothing a push did not name (an older server)', async () => {
    const app = worker();
    const { reply_label: _r, delete_label: _d, sms_commands_url: _c, ...older } = smsData();

    await app.emit('push', push(older));

    expect(app.showNotification.mock.calls[0][1].actions).toEqual([]);
  });
});

describe('a press on one of its buttons', () => {
  it('Reply opens the answer field and posts nothing', async () => {
    const app = worker(commands());

    await app.emit('notificationclick', click('sms_reply'));

    expect(app.fetch).not.toHaveBeenCalled();
    expect(app.client.navigate).toHaveBeenCalledWith(`https://lia.test${URL_OPEN}&reply=1`);
  });

  it('Delete erases that one message with the session, through the two steps, and opens nothing', async () => {
    const app = worker(commands());

    await app.emit('notificationclick', click('sms_delete'));

    expect(app.fetch).toHaveBeenCalledTimes(2);
    const [proposeUrl, propose] = app.fetch.mock.calls[0];
    expect(proposeUrl).toBe(COMMANDS);
    expect(propose.credentials).toBe('include');
    expect(JSON.parse(String(propose.body))).toEqual({
      operation_id: 'sms_messages.delete',
      payload: { message_ids: [MESSAGE] },
    });
    const [confirmUrl, confirm] = app.fetch.mock.calls[1];
    expect(confirmUrl).toBe(`${COMMANDS}/${COMMAND}/confirm`);
    expect(confirm.credentials).toBe('include');
    expect(JSON.parse(String(confirm.body))).toEqual({ content_digest: 'digest' });
    expect(app.client.focus).not.toHaveBeenCalled();
    expect(app.openWindow).not.toHaveBeenCalled();
  });

  it.each([
    ['another message', { before: { sms_messages_to_delete: { message_ids: ['other'] } } }],
    ['two messages', { before: { sms_messages_to_delete: { message_ids: [MESSAGE, 'other'] } } }],
    ['an expired proposal', { expires_at: new Date(Date.now() - 1000).toISOString() }],
  ])('confirms nothing for %s, and opens the message instead', async (_, overrides) => {
    const app = worker(commands(overrides));

    await app.emit('notificationclick', click('sms_delete'));

    expect(app.fetch).toHaveBeenCalledOnce();
    expect(app.client.focus).toHaveBeenCalledOnce();
  });

  it('opens the message when the session is gone', async () => {
    const app = worker(async () => ({ ok: false, json: async () => ({ detail: 'expired' }) }));

    await app.emit('notificationclick', click('sms_delete'));

    expect(app.client.focus).toHaveBeenCalledOnce();
  });

  it('opens the message when the server cannot be reached', async () => {
    const app = worker(async () => {
      throw new TypeError('Failed to fetch');
    });

    await app.emit('notificationclick', click('sms_delete'));

    expect(app.client.focus).toHaveBeenCalledOnce();
  });

  it('posts nothing toward an address that is not the commands route', async () => {
    const app = worker(commands());

    await app.emit(
      'notificationclick',
      click('sms_delete', smsData({ sms_commands_url: 'https://evil.test/sms/commands/x' }))
    );

    expect(app.fetch).not.toHaveBeenCalled();
    expect(app.client.focus).toHaveBeenCalledOnce();
  });

  it('a press on the body opens the message and posts nothing', async () => {
    const app = worker(commands());

    await app.emit('notificationclick', click(undefined));

    expect(app.fetch).not.toHaveBeenCalled();
    expect(app.client.navigate).toHaveBeenCalledWith(`https://lia.test${URL_OPEN}`);
  });
});
