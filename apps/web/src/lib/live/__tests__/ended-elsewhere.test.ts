import { describe, expect, it, vi } from 'vitest';

import { onLiveSessionEnded, receiveLiveSessionEnded } from '../ended-elsewhere';

describe('live_session_ended signal', () => {
  it('tells every listener which session ended', () => {
    const first = vi.fn();
    const second = vi.fn();
    const stopFirst = onLiveSessionEnded(first);
    const stopSecond = onLiveSessionEnded(second);

    receiveLiveSessionEnded({ session_id: 'abc' });

    expect(first).toHaveBeenCalledWith('abc');
    expect(second).toHaveBeenCalledWith('abc');
    stopFirst();
    stopSecond();
  });

  it('drops a signal that names no session, and stops telling an unsubscribed listener', () => {
    const listener = vi.fn();
    const stop = onLiveSessionEnded(listener);

    receiveLiveSessionEnded({});
    receiveLiveSessionEnded({ session_id: 42 });
    receiveLiveSessionEnded({ session_id: '' });
    expect(listener).not.toHaveBeenCalled();

    stop();
    receiveLiveSessionEnded({ session_id: 'abc' });
    expect(listener).not.toHaveBeenCalled();
  });
});
