/**
 * The doors any tool can open (lot 5): a door that leads nowhere on this instance is simply absent,
 * and it answers to the operator's switch, not to the deployment's ceiling alone. A reminder set
 * from a mail keeps that mail as its source (owner, 2026-12-02).
 */
import { renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import type { AppConfig } from '@/hooks/useAppConfig';
import type { MailSourceRef } from '@/lib/workbench/record-sources';

const { microphone, post } = vi.hoisted(() => ({
  microphone: { reachable: true },
  post: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'UTC' } }) }));
vi.mock('@/hooks/useVoiceInput', () => ({ canRecordVoice: () => microphone.reachable }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { post },
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }));

import { useAssistHost } from '../useAssistHost';

const BASE: AppConfig = {
  sse: { heartbeat_interval_seconds: 30 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['en'], default_language: 'en' },
  features: {
    tool_approval_enabled: false,
    attachments_enabled: true,
    rag_spaces_enabled: false,
    rag_spaces_embedding_model: 'a-model',
    journals_enabled: false,
  },
  api_version: 'v1',
};

function configWith(enabled: readonly string[]): AppConfig {
  const capabilities = Object.fromEntries(
    ['workboard', 'rag_spaces', 'meetings', 'stt', 'tts', 'tool_assists'].map(key => [
      key,
      { enabled: enabled.includes(key), family: 'work' },
    ])
  );
  return { ...BASE, capabilities };
}

function doorsOf(config: AppConfig | null) {
  return renderHook(() => useAssistHost('en', config)).result.current.doors;
}

describe('useAssistHost', () => {
  it('offers no dictation where the page cannot reach a microphone', () => {
    microphone.reachable = false;

    expect(doorsOf(configWith(['stt'])).dictates).toBe(false);

    microphone.reachable = true;
  });

  it('always offers to be reminded, and nothing else before the configuration is read', () => {
    const doors = doorsOf(null);

    expect(doors.remind).toBeTypeOf('function');
    expect(doors.confide).toBeUndefined();
    expect(doors.keep).toBeUndefined();
    expect(doors.meetings).toBe(false);
  });

  it('hands to LIA where the board is on', () => {
    expect(doorsOf(configWith(['workboard'])).confide).toBeTypeOf('function');
    expect(doorsOf(configWith([])).confide).toBeUndefined();
  });

  it('keeps in a space only where its route exists: spaces on and the assists mounted', () => {
    expect(doorsOf(configWith(['rag_spaces', 'tool_assists'])).keep).toBeTypeOf('function');
    expect(doorsOf(configWith(['rag_spaces'])).keep).toBeUndefined();
    expect(doorsOf(configWith(['tool_assists'])).keep).toBeUndefined();
  });

  it('reads each voice’s own switch', () => {
    const doors = doorsOf(configWith(['stt']));

    expect(doors.dictates).toBe(true);
    expect(doors.reads).toBe(false);
  });

  it('follows the operator’s verdict on meetings over the deployment’s ceiling', () => {
    const base = configWith([]);
    const config = { ...base, features: { ...base.features, meetings_enabled: true } };

    expect(doorsOf(config).meetings).toBe(false);
  });
});

/** A tool's screen: its « Remind me », and the dialogs the host draws. */
function Host({ source }: { source?: MailSourceRef }) {
  const { doors, dialogs } = useAssistHost('en', configWith([]));
  return (
    <>
      <button type="button" onClick={() => doors.remind('Call Ana back', source)}>
        remind
      </button>
      {dialogs}
    </>
  );
}

async function remindAndSave(source?: MailSourceRef) {
  const { user } = renderWithProviders(<Host source={source} />);
  await user.click(screen.getByRole('button', { name: 'remind' }));
  await user.click(await screen.findByRole('button', { name: 'workbench.assist.remind.submit' }));
  await waitFor(() =>
    expect(
      screen.queryByRole('button', { name: 'workbench.assist.remind.submit' })
    ).not.toBeInTheDocument()
  );
}

describe('a reminder set from a mail', () => {
  beforeEach(() => {
    post.mockReset();
    post.mockResolvedValue({ id: 'r1' });
  });

  it('keeps the mail as its source once the reminder is made', async () => {
    // Owner, 2026-12-02: the mail's row then says a reminder was created from it.
    await remindAndSave({ message_id: 'm-42' });

    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[0][0]).toBe('/reminders');
    expect(post.mock.calls[1]).toEqual([
      '/workbench/record-sources',
      {
        record: { kind: 'reminder', container: '', id: 'r1' },
        act: 'created',
        message_id: 'm-42',
      },
    ]);
  });

  it('keeps no source for a reminder set from anything but a mail', async () => {
    await remindAndSave();

    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0][0]).toBe('/reminders');
  });
});
