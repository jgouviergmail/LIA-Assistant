/**
 * The transport of a provider the API named in `LiveSessionStart.provider`
 * (ADR-299). A provider the browser does not speak is a refusal here, never a
 * silent fallback to another one.
 */
import type { LiveTransport } from '../transport';

import { ElevenLabsLiveTransport } from './elevenlabs-ws';
import { ElevenLabsWebRtcTransport } from './elevenlabs-webrtc';
import { FishAudioRealtimeTransport } from './fishaudio-realtime-ws';
import { FishAudioWebRtcTransport } from './fishaudio-webrtc';
import { GeminiLiveTransport } from './gemini-ws';
import { OpenAiLiveTransport } from './openai-webrtc';

const FACTORIES: Readonly<Record<string, () => LiveTransport>> = {
  gemini: () => new GeminiLiveTransport(),
  openai: () => new OpenAiLiveTransport(),
  elevenlabs: () => new ElevenLabsLiveTransport(),
  // An agent: the vendor speaks WebRTC alone, whatever the browser asked for.
  fishaudio: () => new FishAudioWebRtcTransport(),
};

export function createLiveTransport(
  provider: string,
  audioTransport?: 'websocket' | 'webrtc'
): LiveTransport {
  if (provider === 'elevenlabs' && audioTransport === 'webrtc') {
    return new ElevenLabsWebRtcTransport();
  }
  // The same connector's Realtime API model (ADR-300 amendment 2026-12-17): the API
  // serves its session on a socket, an agent's on WebRTC — the wire it NAMED says
  // which; a start that names none keeps the agent's.
  if (provider === 'fishaudio' && audioTransport === 'websocket') {
    return new FishAudioRealtimeTransport();
  }
  const factory = FACTORIES[provider];
  if (!factory) throw new Error(`live_provider_unsupported:${provider}`);
  return factory();
}
