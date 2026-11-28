/**
 * The zone a person's times are shown in: their account's, which the server always sets (its
 * default is the server's to own, never restated here); before the account answers, the
 * device's own zone stands in — never a zone written in the code.
 */
import { afterEach, expect, it, vi } from 'vitest';
import { accountTimezone } from '../account-timezone';

afterEach(() => {
  vi.restoreAllMocks();
});

it('shows times in the account zone', () => {
  expect(accountTimezone({ timezone: 'America/New_York' })).toBe('America/New_York');
});

it('lets the device zone stand in until the account answers, or when it names none', () => {
  vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockReturnValue({
    ...new Intl.DateTimeFormat('en').resolvedOptions(),
    timeZone: 'Asia/Tokyo',
  });
  for (const unknown of [undefined, null, {}, { timezone: null }, { timezone: '' }]) {
    expect(accountTimezone(unknown)).toBe('Asia/Tokyo');
  }
});
