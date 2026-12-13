'use client';

/**
 * The live view of a page the agent handed to the person (ADR-403).
 *
 * Opens ONE socket with a one-minute ticket, shows the frames Chromium draws, relays the
 * page's dialogs, and sends the person's taps, words and keys. The state is a pure reducer;
 * the socket is closed when the view unmounts or the person lets go. Nothing typed is kept
 * here beyond the call that sends it.
 */

import { useCallback, useEffect, useReducer, useRef } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { ApiError } from '@/lib/api-client';
import {
  liveViewUrl,
  parseLiveMessage,
  type FrameFit,
  type LiveOutcome,
  type LiveViewMessage,
  type TakeoverTicket,
} from '@/lib/browser-takeover';

export type LiveStatus = 'connecting' | 'live' | 'ended' | 'failed';

export interface LiveViewState {
  status: LiveStatus;
  /** The newest frame, as a `data:` URL (never stored anywhere else). */
  frame: string | null;
  /** The message of a dialog the page opened and waits on. */
  dialog: string | null;
  outcome: LiveOutcome | null;
  /** The last command the page did not take. */
  refused: boolean;
}

export type LiveViewAction =
  | { type: 'message'; message: LiveViewMessage }
  | { type: 'closed' }
  | { type: 'failed' }
  | { type: 'answered' };

export const INITIAL_LIVE_VIEW: LiveViewState = {
  status: 'connecting',
  frame: null,
  dialog: null,
  outcome: null,
  refused: false,
};

/** Pure: how a socket event moves the view. An ended view stays ended. */
export function liveViewReducer(state: LiveViewState, action: LiveViewAction): LiveViewState {
  if (state.status === 'ended' || state.status === 'failed') return state;
  switch (action.type) {
    case 'message': {
      const { message } = action;
      if (message.type === 'frame') {
        return {
          ...state,
          status: 'live',
          frame: `data:image/jpeg;base64,${message.data}`,
          refused: false,
        };
      }
      if (message.type === 'dialog') return { ...state, dialog: message.message };
      if (message.type === 'refused') return { ...state, refused: true };
      return { ...state, status: 'ended', outcome: message.outcome, dialog: null };
    }
    case 'answered':
      return { ...state, dialog: null };
    case 'closed':
      // A socket that closes before saying how the view ended dropped: the page still waits.
      return { ...state, status: 'ended', outcome: 'left', dialog: null };
    case 'failed':
      return { ...state, status: 'failed', dialog: null };
  }
}

/** What the person can do on the live page. */
export interface LiveViewControls {
  state: LiveViewState;
  /** Lay the page out for the box it is shown in (sent again whenever the socket opens). */
  fit: (width: number, height: number) => void;
  tap: (x: number, y: number) => void;
  scroll: (dy: number) => void;
  typeText: (text: string) => void;
  pressKey: (key: string) => void;
  answerDialog: (accept: boolean) => void;
  finish: (keep: boolean) => void;
  cancel: () => void;
}

export function useLiveView(takeoverId: string): LiveViewControls {
  const [state, dispatch] = useReducer(liveViewReducer, INITIAL_LIVE_VIEW);
  const socketRef = useRef<WebSocket | null>(null);
  // The box the page is shown in, as last measured: a socket still opening receives it on open.
  const fitRef = useRef<FrameFit | null>(null);
  const { mutate: requestTicket } = useApiMutation<undefined, TakeoverTicket>({
    method: 'POST',
    componentName: 'useLiveView',
  });

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    requestTicket(`/browser/takeovers/${encodeURIComponent(takeoverId)}/ticket`)
      .then(ticket => {
        if (disposed || !ticket) return;
        const opened = new WebSocket(
          liveViewUrl(ticket.ticket, process.env.NEXT_PUBLIC_API_URL, window.location)
        );
        socket = opened;
        socketRef.current = opened;
        opened.onopen = () => {
          const size = fitRef.current;
          if (size) opened.send(JSON.stringify({ type: 'fit', ...size }));
        };
        opened.onmessage = event => {
          const message = parseLiveMessage(event.data);
          if (message) dispatch({ type: 'message', message });
        };
        opened.onclose = () => dispatch({ type: 'closed' });
        opened.onerror = () => dispatch({ type: 'failed' });
      })
      .catch((error: unknown) => {
        if (disposed) return;
        const refused = error instanceof ApiError ? error.status : null;
        if (refused === 409) {
          // The server saw this person give the page back (a reloaded page, or a view whose
          // end never arrived, forgot it): the view ended « done », and the card answers.
          dispatch({ type: 'message', message: { type: 'ended', outcome: 'done' } });
        } else if (refused === 404) {
          // No ticket for a request the server no longer holds (closed or past its time):
          // the page waits for nobody, which is no failure to retry.
          dispatch({ type: 'message', message: { type: 'ended', outcome: 'expired' } });
        } else {
          dispatch({ type: 'failed' });
        }
      });
    return () => {
      disposed = true;
      socketRef.current = null;
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onclose = null;
        socket.onerror = null;
        socket.close();
      }
    };
  }, [takeoverId, requestTicket]);

  const send = useCallback((command: Record<string, unknown>) => {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(command));
  }, []);

  return {
    state,
    fit: useCallback(
      (width, height) => {
        fitRef.current = { width, height };
        send({ type: 'fit', width, height });
      },
      [send]
    ),
    tap: useCallback((x, y) => send({ type: 'tap', x, y }), [send]),
    scroll: useCallback(dy => send({ type: 'scroll', dy }), [send]),
    typeText: useCallback(text => send({ type: 'text', text }), [send]),
    pressKey: useCallback(key => send({ type: 'key', key }), [send]),
    answerDialog: useCallback(
      accept => {
        send({ type: 'dialog', accept });
        dispatch({ type: 'answered' });
      },
      [send]
    ),
    finish: useCallback(keep => send({ type: 'done', keep }), [send]),
    cancel: useCallback(() => send({ type: 'cancelled' }), [send]),
  };
}
