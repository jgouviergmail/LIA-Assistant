import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import {
  INITIAL_LIVE_VIEW,
  liveViewReducer,
  useLiveView,
  type LiveViewState,
} from '@/hooks/useLiveView';
import { ApiError } from '@/lib/api-client';

const mockUseApiMutation = vi.hoisted(() => vi.fn());
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation: mockUseApiMutation }));

/** A WebSocket the test drives: what the view sends is recorded, what the server says is pushed. */
class FakeSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static instances: FakeSocket[] = [];
  /** The state a new socket starts in: open at once unless a test opens it itself. */
  static startState = FakeSocket.OPEN;
  readonly url: string;
  readyState = FakeSocket.startState;
  sent: unknown[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(JSON.parse(data));
  }

  close() {
    this.closed = true;
  }

  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }

  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }
}

describe('the live view reducer (pure)', () => {
  const live: LiveViewState = { ...INITIAL_LIVE_VIEW, status: 'live', frame: 'data:x' };

  it('shows each frame, relays a dialog and ends once', () => {
    const framed = liveViewReducer(INITIAL_LIVE_VIEW, {
      type: 'message',
      message: { type: 'frame', data: 'AAAA', width: 1280, height: 720 },
    });
    expect(framed).toMatchObject({ status: 'live', frame: 'data:image/jpeg;base64,AAAA' });

    const asked = liveViewReducer(framed, {
      type: 'message',
      message: { type: 'dialog', message: 'Sure?' },
    });
    expect(asked.dialog).toBe('Sure?');
    expect(liveViewReducer(asked, { type: 'answered' }).dialog).toBeNull();

    const ended = liveViewReducer(asked, {
      type: 'message',
      message: { type: 'ended', outcome: 'done' },
    });
    expect(ended).toMatchObject({ status: 'ended', outcome: 'done', dialog: null });
    expect(liveViewReducer(ended, { type: 'closed' })).toBe(ended);
  });

  it('reads a socket closed before any word as a dropped view: the page still waits', () => {
    expect(liveViewReducer(live, { type: 'closed' })).toMatchObject({
      status: 'ended',
      outcome: 'left',
    });
  });

  it('says a command the page refused, until the next frame', () => {
    const refused = liveViewReducer(live, {
      type: 'message',
      message: { type: 'refused', code: 'invalid_command' },
    });
    expect(refused.refused).toBe(true);
    expect(
      liveViewReducer(refused, {
        type: 'message',
        message: { type: 'frame', data: 'B', width: 1, height: 1 },
      }).refused
    ).toBe(false);
  });
});

describe('useLiveView', () => {
  const requestTicket = vi.fn();

  beforeEach(() => {
    FakeSocket.instances = [];
    FakeSocket.startState = FakeSocket.OPEN;
    requestTicket.mockResolvedValue({
      ticket: 'tk-1',
      site: 'example.org',
      reason: 'sign_in',
      expires_at: '2999-01-01T00:00:00Z',
    });
    mockUseApiMutation.mockReturnValue({ mutate: requestTicket });
    vi.stubGlobal('WebSocket', FakeSocket);
    vi.stubEnv('NEXT_PUBLIC_API_URL', 'https://api.example');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.clearAllMocks();
  });

  it('opens one socket with its ticket and sends the person’s commands', async () => {
    const { result } = renderHook(() => useLiveView('t-1'));
    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));
    const socket = FakeSocket.instances[0];

    expect(requestTicket).toHaveBeenCalledWith('/browser/takeovers/t-1/ticket');
    expect(socket.url).toBe('wss://api.example/api/v1/browser/takeovers/live?ticket=tk-1');

    act(() => socket.receive({ type: 'frame', data: 'AAAA', width: 1280, height: 720 }));
    expect(result.current.state.status).toBe('live');

    act(() => {
      result.current.tap(0.5, 0.25);
      result.current.typeText('ada');
      result.current.pressKey('Enter');
      result.current.scroll(400);
      result.current.finish(true);
    });
    expect(socket.sent).toEqual([
      { type: 'tap', x: 0.5, y: 0.25 },
      { type: 'text', text: 'ada' },
      { type: 'key', key: 'Enter' },
      { type: 'scroll', dy: 400 },
      { type: 'done', keep: true },
    ]);
  });

  it('lays the page out for the box at once on an open socket', async () => {
    const { result } = renderHook(() => useLiveView('t-1'));
    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));

    act(() => result.current.fit(364, 600));

    expect(FakeSocket.instances[0].sent).toEqual([{ type: 'fit', width: 364, height: 600 }]);
  });

  it('sends the box measured before the socket opened as soon as it opens', async () => {
    FakeSocket.startState = FakeSocket.CONNECTING;
    const { result } = renderHook(() => useLiveView('t-1'));
    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));
    const socket = FakeSocket.instances[0];

    act(() => result.current.fit(364, 600));
    expect(socket.sent).toEqual([]); // nothing leaves a socket still opening

    act(() => socket.open());

    expect(socket.sent).toEqual([{ type: 'fit', width: 364, height: 600 }]);
  });

  it('closes its socket when it unmounts', async () => {
    const { unmount } = renderHook(() => useLiveView('t-1'));
    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));

    unmount();

    expect(FakeSocket.instances[0].closed).toBe(true);
  });

  it('says it failed when no ticket comes', async () => {
    requestTicket.mockRejectedValue(new ApiError('unavailable', 503));

    const { result } = renderHook(() => useLiveView('t-1'));

    await waitFor(() => expect(result.current.state.status).toBe('failed'));
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it('reads a request the server no longer holds as a page that waits for nobody', async () => {
    requestTicket.mockRejectedValue(new ApiError('not found', 404));

    const { result } = renderHook(() => useLiveView('t-gone'));

    await waitFor(() => expect(result.current.state.status).toBe('ended'));
    expect(result.current.state.outcome).toBe('expired');
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it('reads a page the person already gave back as a view that ended « done »', async () => {
    // A reloaded page, or one that never heard its view end: the server says what it saw,
    // and the card then answers for the person instead of declining.
    requestTicket.mockRejectedValue(
      new ApiError('conflict', 409, { detail: { error_code: 'GIVEN_BACK' } })
    );

    const { result } = renderHook(() => useLiveView('t-given'));

    await waitFor(() => expect(result.current.state.status).toBe('ended'));
    expect(result.current.state.outcome).toBe('done');
    expect(FakeSocket.instances).toHaveLength(0);
  });
});
