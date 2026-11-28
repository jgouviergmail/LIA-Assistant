/**
 * Whether this browser can hold a live session at all (ADR-299): a WebSocket
 * to the provider, an audio worklet for the microphone, a media device to
 * open. `navigator.mediaDevices` is undefined outside a secure context — a
 * self-hosted install reached over plain HTTP on a LAN — and an old WebView
 * has no worklet. Asked BEFORE the credential is minted, so an unsupported
 * browser costs no session, no claim and no mint; asked after, the failure
 * surfaced as « microphone denied » on a session already counted.
 */
export function isLiveSupported(): boolean {
  if (typeof window === 'undefined') return false;
  return (
    typeof WebSocket === 'function' &&
    typeof AudioContext === 'function' &&
    typeof AudioWorkletNode === 'function' &&
    typeof navigator.mediaDevices?.getUserMedia === 'function'
  );
}

/**
 * An iPhone, iPad or iPod browser: the live session's audio travels over
 * WebRTC there, PCM playback gets headroom, and a sleeping session's wake
 * word only hears a screen that stays on (ADR-329).
 */
export function isAppleMobile(): boolean {
  return typeof navigator !== 'undefined' && /iPhone|iPad|iPod/.test(navigator.userAgent);
}

/** Only a desktop-style Macintosh UA needs a hint to distinguish an iPad from a Mac. */
export function trainingAppleMobileHint(): boolean | undefined {
  if (typeof navigator === 'undefined' || !/Macintosh/i.test(navigator.userAgent)) return undefined;
  return navigator.maxTouchPoints > 1;
}
