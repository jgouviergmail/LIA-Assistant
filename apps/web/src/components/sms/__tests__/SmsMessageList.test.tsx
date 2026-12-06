import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { SLIDE_START, slideFinger } from '@/__tests__/finger-slide';
import { SmsErasureProvider } from '../SmsErasure';
import { SmsMessageList } from '../SmsMessageList';
import { projectSmsDays } from '@/lib/sms/timeline';
import type { SmsMessage } from '@/types/sms';
function message(id: string, received_at: string, body = 'SMS'): SmsMessage {
  return {
    id,
    direction: 'in',
    state: null,
    author: null,
    in_reply_to_id: null,
    error_code: null,
    received_at,
    body,
    sender: '+33612345678',
    display_name: 'Alice',
    identity_source: 'contact',
    identity_state: 'resolved',
    relation_key: null,
    date_kind: 'received',
    origin: 'iphone',
  };
}
it('groups in the account civil day and orders messages newest first without mutating input', () => {
  const one = message('one', '2026-10-18T22:30:00Z'),
    two = message('two', '2026-10-18T21:30:00Z');
  const input = [two, one];
  const groups = projectSmsDays(input, 'fr', 'Europe/Paris');
  expect(groups.map(group => group.key)).toEqual(['2026-10-19', '2026-10-18']);
  expect(input).toEqual([two, one]);
  expect(projectSmsDays(input, 'en', 'America/New_York')).toHaveLength(1);
});
it('renders an SMS body and sender as literal text rather than HTML or active links', () => {
  const body = '<img src=x onerror="alert(1)"> https://untrusted.example';
  const { container } = render(
    <SmsMessageList
      messages={[message('one', '2026-10-18T22:30:00Z', body)]}
      lng="en"
      timezone="Europe/Paris"
    />
  );
  expect(screen.getByText(body)).toBeVisible();
  expect(container.querySelector('img')).toBeNull();
  expect(container.querySelector('a')).toBeNull();
  expect(screen.getByText('Alice')).toBeVisible();
});
it.each([
  ['left', -160],
  ['right', 160],
])('erases a message a finger slides %s, as its button does (2026-12-05)', async (_way, by) => {
  const request = vi.fn().mockResolvedValue(undefined);
  render(
    <SmsErasureProvider value={{ busy: false, request }}>
      <SmsMessageList
        messages={[message('one', '2026-10-18T22:30:00Z')]}
        lng="en"
        timezone="Europe/Paris"
      />
    </SmsErasureProvider>
  );
  const surface = screen.getByText('SMS').closest('[data-swipe-surface]') as HTMLElement;

  slideFinger(surface, SLIDE_START.x + by);

  await waitFor(() => expect(request).toHaveBeenCalledWith({ message_ids: ['one'] }));
});
it('does not slide while an erasure is on its way, nor where the page offers none', async () => {
  const request = vi.fn();
  const busy = render(
    <SmsErasureProvider value={{ busy: true, request }}>
      <SmsMessageList
        messages={[message('one', '2026-10-18T22:30:00Z')]}
        lng="en"
        timezone="Europe/Paris"
      />
    </SmsErasureProvider>
  );
  slideFinger(
    screen.getByText('SMS').closest('[data-swipe-surface]') as HTMLElement,
    SLIDE_START.x - 160
  );
  busy.unmount();

  render(
    <SmsMessageList
      messages={[message('one', '2026-10-18T22:30:00Z')]}
      lng="en"
      timezone="Europe/Paris"
    />
  );
  const bare = screen.getByText('SMS').closest('[data-swipe-surface]') as HTMLElement;
  slideFinger(bare, SLIDE_START.x - 160);

  await act(async () => undefined);
  expect(request).not.toHaveBeenCalled();
  expect(bare.style.transform).toBe('');
});
it('leaves a slid message’s erase button to the keyboard and the ear on a phone (owner, 2026-12-05)', () => {
  const request = vi.fn();
  render(
    <SmsErasureProvider value={{ busy: false, request }}>
      <SmsMessageList
        messages={[message('one', '2026-10-18T22:30:00Z')]}
        lng="en"
        timezone="Europe/Paris"
      />
    </SmsErasureProvider>
  );
  const erase = screen.getByRole('button', { name: /sms\.erase_message/ });

  // Still named, still in the keyboard's order, still acting: only the eye loses it on a phone.
  expect(erase.parentElement?.className).toMatch(/max-sm:sr-only/);
  expect(erase.parentElement?.className).toMatch(/max-sm:focus-within:not-sr-only/);
  fireEvent.click(erase);
  expect(request).toHaveBeenCalledWith({ message_ids: ['one'] });
});
