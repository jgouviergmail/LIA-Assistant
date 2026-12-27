/**
 * Fish Audio's Realtime API (`realtime-1-mini`) over a raw WebSocket — the Fish
 * Audio connector's second wire, with no agent (ADR-300 amendment 2026-12-17).
 *
 * The protocol is the vendor's own, the OpenAI Realtime GA one: `session.update`
 * once `session.created` arrived, then `input_audio_buffer.append` and
 * `conversation.item.create` out; `response.output_audio.delta`, the two
 * transcriptions, `response.function_call_arguments.done` and `response.done`
 * in. Measured 2026-12-17 in a real Chromium at LIA's dev origin:
 *
 * - the single-use `ek-fish-` token the API minted is accepted as the socket's
 *   `bearer` SUBPROTOCOL (a browser cannot set a header), bound to the origin;
 * - the session the API rendered is taken (`session.updated`): the voice, the
 *   24 kHz PCM both ways, the semantic turn detection, the function tools;
 * - ONE response says a short line and calls the function; once its
 *   `function_call_output` is sent the model goes on by itself in a new
 *   response — nothing more is asked of it;
 * - « one conversation per connection »: nothing resumes, and the token was
 *   minted to outlive any cap — LIA's own clock ends the session.
 */
import { arrayBufferToBase64, base64ToArrayBuffer } from '../base64';
import { closeWords } from '../session-machine';
import type { LiveTransport } from '../transport';
import type {
  LiveConnectOptions,
  LiveDelegation,
  LiveDelivery,
  LiveTransportAudio,
  LiveTransportEvents,
} from '../types';

export const FISHAUDIO_REALTIME_WS_URL = 'wss://api.fish.audio/v1/realtime';

/**
 * 24 kHz both ways, 40 ms chunks: the rate the API renders in the session
 * (`FISHAUDIO_REALTIME_SAMPLE_RATE`) and the top of the vendor's 20-100 ms range.
 */
export const FISHAUDIO_REALTIME_AUDIO: LiveTransportAudio = {
  ownership: 'pcm',
  inputRate: 24000,
  outputRate: 24000,
  chunkMs: 40,
};

/** The subprotocol the vendor reads a browser token from (measured 2026-12-17). */
const BEARER_SUBPROTOCOL = 'bearer';
export const FISHAUDIO_REALTIME_CLOSE_WAIT_MS = 3000;

type Json = Record<string, unknown>;

const FRAME_DECODER = new TextDecoder();

/** The text of a frame, whether the socket handed a string or bytes. */
function frameText(data: unknown): string {
  if (typeof data === 'string') return data;
  if (data instanceof ArrayBuffer) return FRAME_DECODER.decode(data);
  if (ArrayBuffer.isView(data)) return FRAME_DECODER.decode(data);
  throw new Error('live_bad_frame');
}

function asRecord(value: unknown): Json | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Json)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null;
}

/** A function call of the model as the seam speaks it: the request, and the call itself. */
function delegationOf(message: Json): LiveDelegation | null {
  const id = text(message.call_id);
  const name = text(message.name);
  if (!id || !name) return null;
  let args: Json = {};
  try {
    args = asRecord(JSON.parse(String(message.arguments ?? '{}'))) ?? {};
  } catch {
    // Arguments that are not JSON reach the tool door empty: it answers what is missing.
  }
  const request = args.request;
  return { id, request: typeof request === 'string' ? request : null, call: { name, args } };
}

export class FishAudioRealtimeTransport implements LiveTransport {
  readonly audio = FISHAUDIO_REALTIME_AUDIO;
  private socket: WebSocket | null = null;
  private events: LiveTransportEvents = {};
  /** Between `response.created` and `response.done`: a person speaking then interrupts it. */
  private responding = false;
  private closing: Promise<void> | null = null;

  get isOpen(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  connect(options: LiveConnectOptions, events: LiveTransportEvents): Promise<void> {
    this.events = events;
    const model = text(options.setup.model);
    const session = asRecord(options.setup.session);
    if (!model || !session) return Promise.reject(new Error('live_setup_invalid'));
    return new Promise((resolve, reject) => {
      let settled = false;
      const socket = new WebSocket(
        `${FISHAUDIO_REALTIME_WS_URL}?model=${encodeURIComponent(model)}`,
        [BEARER_SUBPROTOCOL, options.credential]
      );
      socket.binaryType = 'arraybuffer';
      this.socket = socket;
      socket.onerror = () => {
        // An error before the session is followed by a close carrying the code:
        // the connect settles there, with the code and the reason.
        this.events.onError?.(new Error('live_socket_error'));
      };
      socket.onclose = event => {
        if (this.socket === socket) this.socket = null;
        if (!settled) {
          settled = true;
          reject(new Error(closeWords(event.code, event.reason)));
          return;
        }
        this.events.onClosed?.(event.code, event.reason);
      };
      socket.onmessage = event => {
        let message: Json | null;
        try {
          message = asRecord(JSON.parse(frameText(event.data)));
        } catch (error) {
          this.events.onError?.(error instanceof Error ? error : new Error('live_bad_frame'));
          return;
        }
        if (!message) return;
        if (message.type === 'session.created' && !settled) {
          socket.send(JSON.stringify({ type: 'session.update', session }));
          return;
        }
        if (message.type === 'session.updated' && !settled) {
          settled = true;
          this.events.onReady?.();
          resolve();
          return;
        }
        if (message.type === 'error' && !settled) {
          // A setup the vendor refused: the session never opened.
          settled = true;
          const error = asRecord(message.error);
          reject(new Error(`live_setup_refused:${text(error?.code) ?? 'error'}`));
          socket.close(1000, '');
          return;
        }
        this.dispatch(message);
      };
    });
  }

  private dispatch(message: Json): void {
    // An event the seam does not read is let go: only an entry of the table is ever called.
    if (typeof message.type !== 'string' || !this.handlers.has(message.type)) return;
    const handler = this.handlers.get(message.type);
    if (typeof handler === 'function') handler(message);
  }

  /** What each server event does, one entry per event the seam reads. */
  private readonly handlers: ReadonlyMap<string, (message: Json) => void> = new Map([
    [
      'response.output_audio.delta',
      (message: Json) => {
        const delta = text(message.delta);
        if (delta) this.events.onAudio?.(base64ToArrayBuffer(delta));
      },
    ],
    [
      'conversation.item.input_audio_transcription.completed',
      (message: Json) => {
        const heard = text(message.transcript);
        if (heard) this.events.onTranscript?.('user', heard);
      },
    ],
    [
      'response.output_audio_transcript.done',
      (message: Json) => {
        // The whole line once: the fragments carry no separator the seam could join.
        const spoken = text(message.transcript);
        if (spoken) this.events.onTranscript?.('assistant', spoken);
      },
    ],
    [
      'response.created',
      () => {
        this.responding = true;
      },
    ],
    [
      'input_audio_buffer.speech_started',
      () => {
        // The vendor cuts its own reply at the person's voice: what was queued goes.
        if (this.responding) this.events.onInterrupted?.();
      },
    ],
    [
      'response.function_call_arguments.done',
      (message: Json) => {
        const delegation = delegationOf(message);
        if (delegation) this.events.onDelegation?.([delegation]);
      },
    ],
    [
      'response.done',
      () => {
        this.responding = false;
        this.events.onGenerationComplete?.();
        this.events.onTurnComplete?.('provider_turn_complete');
      },
    ],
    [
      'error',
      (message: Json) => {
        const error = asRecord(message.error);
        this.events.onError?.(new Error(`live_provider_error:${text(error?.code) ?? 'error'}`));
      },
    ],
  ]);

  private send(payload: Json): void {
    if (!this.socket || !this.isOpen) return;
    this.socket.send(JSON.stringify(payload));
  }

  sendAudio(pcm16: ArrayBuffer): void {
    this.send({ type: 'input_audio_buffer.append', audio: arrayBufferToBase64(pcm16) });
  }

  sendText(words: string): void {
    // A late answer is read as if the person had said it, then answered.
    this.send({
      type: 'conversation.item.create',
      item: { type: 'message', role: 'user', content: [{ type: 'input_text', text: words }] },
    });
    this.send({ type: 'response.create' });
  }

  answerDelegation(
    id: string,
    result: string,
    _delivery: LiveDelivery,
    note: string | null = null
  ): void {
    // No scheduling on this wire: the model goes on by itself once every call has
    // its result. The note rides the output as its own field (the mandate names it).
    this.send({
      type: 'conversation.item.create',
      item: {
        type: 'function_call_output',
        call_id: id,
        output: JSON.stringify(note ? { result, tone: note } : { result }),
      },
    });
  }

  setInputActive(_on: boolean): void {
    // The vendor's own turn detection reads the stream: a paused microphone sends
    // nothing, and nothing has to be told.
  }

  async close(): Promise<void> {
    if (this.closing) return this.closing;
    const socket = this.socket;
    this.responding = false;
    if (!socket || socket.readyState === WebSocket.CLOSED) return;
    const previous = socket.onclose;
    this.closing = new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => {
        socket.onclose = previous;
        reject(new Error('live_socket_close_unconfirmed'));
      }, FISHAUDIO_REALTIME_CLOSE_WAIT_MS);
      socket.onclose = event => {
        clearTimeout(timer);
        socket.onclose = previous;
        previous?.call(socket, event);
        resolve();
      };
      socket.close(1000, '');
    });
    try {
      await this.closing;
    } finally {
      this.closing = null;
    }
  }
}
