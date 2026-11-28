import { afterEach, describe, expect, it } from 'vitest';

import { APPLICATION_HANDOFF_TTL_MS } from '@/lib/constants';
import {
  forgetChanges,
  offerChange,
  takeChange,
  type RecordRef,
} from '@/lib/workbench/record-sources';

const EVENT: RecordRef = { kind: 'event', container: 'primary', id: 'ev-1' };
const MAIL = { message_id: 'm-1' };

describe('a change offered from a mail', () => {
  afterEach(() => forgetChanges());

  it('is taken once, by the edit of that record saved by that account', () => {
    offerChange('me', EVENT, MAIL, 1_000);

    expect(takeChange('someone else', EVENT, 1_001)).toBeNull();
    expect(takeChange('me', { ...EVENT, id: 'ev-2' }, 1_001)).toBeNull();
    expect(takeChange('me', { ...EVENT, kind: 'task' }, 1_001)).toBeNull();
    expect(takeChange('me', EVENT, 1_002)).toEqual(MAIL);
    // Once: a second save of the same record is no change from the mail.
    expect(takeChange('me', EVENT, 1_003)).toBeNull();
  });

  it('is forgotten past the time a handoff is held', () => {
    offerChange('me', EVENT, MAIL, 1_000);

    expect(takeChange('me', EVENT, 1_000 + APPLICATION_HANDOFF_TTL_MS)).toBeNull();
  });

  it('names a reminder by its id alone, and the last one offered wins', () => {
    const reminder: RecordRef = { kind: 'reminder', container: '', id: 'r-1' };
    offerChange('me', EVENT, MAIL, 1_000);
    offerChange('me', reminder, { message_id: 'm-2' }, 1_001);

    expect(takeChange('me', EVENT, 1_002)).toBeNull();
    expect(takeChange('me', reminder, 1_002)).toEqual({ message_id: 'm-2' });
  });
});
