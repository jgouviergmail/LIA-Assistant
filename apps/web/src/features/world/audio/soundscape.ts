import type { Ambience, SoundId, EffectSoundId } from './catalogue';
export interface SoundVoice {
  fade(level: number, seconds: number): void;
  stop(afterSeconds?: number): void;
}
export interface DecodedSound {
  bytes: number;
  duration: number;
  start(loop: boolean, offset: number): SoundVoice;
}
export interface SoundBackend {
  activate(): Promise<boolean>;
  setVolume(level: number): void;
  load(id: SoundId, signal: AbortSignal): Promise<DecodedSound>;
  suspend(): void;
  destroy(): void;
}
export const WORLD_AUDIO_CACHE_BYTES = 8 * 1024 * 1024;
/** The longest sound kept: an ambience's thirty seconds, a whole piece of the musician's. */
export const WORLD_AUDIO_MAX_SECONDS = 37;
const FADE = 0.9;
/** How loud the street musician plays at his feet, against the beds and the cues. */
const BUSK_GAIN = 0.5;
/** Seconds he breathes between two pieces; a piece fades out over this when nobody listens. */
const BUSK_PAUSE = 1.5;
const BUSK_FADE = 0.8;
/**
 * Owner-local sound state. Two ambience voices, one cue, the street musician's piece, a bounded
 * cache, no frame-loop work.
 */
export class Soundscape {
  private enabled = false;
  private paused = false;
  private ready = false;
  private activation = 0;
  private disposed = false;
  private scene: Ambience | null = null;
  private playing: Ambience | null = null;
  private current: SoundVoice | null = null;
  private retiring: SoundVoice | null = null;
  private cue: SoundVoice | null = null;
  /** What the single cue voice plays or loads: a message outranks every decor cue. */
  private cueKind: SoundId | null = null;
  private cueUntil = -Infinity;
  private pendingKind: SoundId | null = null;
  private request = 0;
  private pending: AbortController | null = null;
  private noticePending: AbortController | null = null;
  private cache = new Map<SoundId, DecodedSound>();
  private phoneTimer: ReturnType<typeof setTimeout> | null = null;
  private lastCue = -Infinity;
  private lastNotice = -Infinity;
  /** How loud the street musician is heard where the person stands: 0 out of earshot. */
  private busking = 0;
  private busker: (() => SoundId) | null = null;
  private piece: SoundVoice | null = null;
  private piecePending: AbortController | null = null;
  private pieceTimer: ReturnType<typeof setTimeout> | null = null;
  constructor(
    private backend: SoundBackend,
    private clock = { random: Math.random, now: () => performance.now() }
  ) {}
  setVolume(level: number): void {
    if (!this.disposed && Number.isFinite(level))
      this.backend.setVolume(Math.max(0, Math.min(1, level)));
  }
  get decodedBytes(): number {
    return [...this.cache.values()].reduce((sum, clip) => sum + clip.bytes, 0);
  }
  async enable(): Promise<boolean> {
    if (this.disposed) return false;
    this.enabled = true;
    const activation = ++this.activation;
    let ready = false;
    try {
      ready = await this.backend.activate();
    } catch {
      /* A browser refusal belongs only to this activation. */
    }
    if (activation !== this.activation || !this.enabled || this.disposed) {
      if (!this.enabled || this.disposed || this.paused) this.backend.suspend();
      return false;
    }
    this.ready = ready;
    if (!this.ready) {
      this.enabled = false;
      return false;
    }
    if (this.paused) this.backend.suspend();
    await this.reconcile();
    return this.enabled;
  }
  disable(): void {
    this.activation++;
    this.enabled = false;
    this.ready = false;
    this.cancel();
    this.stopBeds(0);
    this.stopCue();
    this.stopPiece(0);
    this.cache.clear();
    this.backend.suspend();
  }
  pause(value: boolean): void {
    if (this.disposed || this.paused === value) return;
    this.paused = value;
    if (value) {
      this.activation++;
      this.cancel();
      this.stopBeds(0);
      this.stopCue();
      this.stopPiece(0);
      this.ready = false;
      this.backend.suspend();
    } else if (this.enabled) void this.enable();
  }
  async select(scene: Ambience | null): Promise<void> {
    if (this.disposed || this.scene === scene) return;
    this.scene = scene;
    this.cancel();
    await this.reconcile();
  }
  private allowed(): boolean {
    return this.enabled && this.ready && !this.paused && !this.disposed;
  }
  private cancel(): void {
    this.request++;
    this.pending?.abort();
    this.pending = null;
    if (this.phoneTimer !== null) clearTimeout(this.phoneTimer);
    this.phoneTimer = null;
  }
  private stopBeds(seconds: number): void {
    this.retiring?.stop();
    this.retiring = this.current;
    if (this.current) {
      this.current.fade(0, seconds);
      this.current.stop(seconds);
    }
    this.current = null;
    this.playing = null;
  }
  private stopCue(): void {
    this.noticePending?.abort();
    this.noticePending = null;
    this.pendingKind = null;
    this.cue?.stop();
    this.cue = null;
    this.cueKind = null;
    this.cueUntil = -Infinity;
  }
  private messageHeld(): boolean {
    return (
      this.pendingKind === 'message' ||
      (this.cueKind === 'message' && this.clock.now() < this.cueUntil)
    );
  }
  private async reconcile(): Promise<void> {
    if (!this.allowed()) return;
    if (this.busking > 0 && !this.piece && !this.piecePending && this.pieceTimer === null)
      void this.playPiece();
    if (this.scene === null) {
      this.stopBeds(FADE);
      return;
    }
    if (this.playing === this.scene || this.pending) return;
    if (this.scene === 'phone') {
      this.stopBeds(FADE);
      this.queuePhone(true);
      return;
    }
    await this.play(this.scene, this.request);
  }
  private queuePhone(first: boolean): void {
    if (this.phoneTimer !== null || !this.allowed() || this.scene !== 'phone') return;
    const request = this.request;
    this.phoneTimer = setTimeout(
      () => {
        this.phoneTimer = null;
        void this.play('phone', request);
      },
      (first ? 20000 : 45000) + this.clock.random() * (first ? 20000 : 30000)
    );
  }
  private async read(id: SoundId, signal: AbortSignal): Promise<DecodedSound> {
    const cached = this.cache.get(id);
    if (cached) {
      this.cache.delete(id);
      this.cache.set(id, cached);
      return cached;
    }
    const clip = await this.backend.load(id, signal);
    if (signal.aborted || this.disposed) throw new Error('World sound cancelled');
    if (
      !Number.isFinite(clip.bytes + clip.duration) ||
      clip.bytes <= 0 ||
      clip.bytes > WORLD_AUDIO_CACHE_BYTES ||
      clip.duration <= 0 ||
      clip.duration > WORLD_AUDIO_MAX_SECONDS
    )
      throw new Error('World sound outside bounds');
    while (
      this.cache.size &&
      (this.decodedBytes + clip.bytes > WORLD_AUDIO_CACHE_BYTES || this.cache.size >= 3)
    ) {
      const oldest = this.cache.keys().next().value;
      if (oldest !== undefined) this.cache.delete(oldest);
    }
    this.cache.set(id, clip);
    return clip;
  }
  private async play(id: Ambience, request: number): Promise<void> {
    if (!this.allowed() || request !== this.request) return;
    const controller = new AbortController();
    this.pending = controller;
    try {
      const clip = await this.read(id, controller.signal);
      if (!this.allowed() || controller.signal.aborted || request !== this.request) return;
      this.stopBeds(FADE);
      this.current = clip.start(
        id !== 'phone',
        id === 'phone' ? 0 : this.clock.random() * Math.max(0, clip.duration - 1)
      );
      this.current.fade(id === 'phone' ? 0.2 : 0.3, FADE);
      this.playing = id;
    } catch {
      if (!controller.signal.aborted && request === this.request) this.stopBeds(0.3);
    } finally {
      if (this.pending === controller) this.pending = null;
      if (id === 'phone' && request === this.request) this.queuePhone(false);
    }
  }
  async notify(): Promise<void> {
    const at = this.clock.now();
    if (!this.allowed() || at - this.lastNotice < 800) return;
    this.lastNotice = at;
    await this.playCue('message', () => true);
  }
  async effect(id: EffectSoundId, current: () => boolean): Promise<void> {
    const at = this.clock.now();
    if (
      !this.allowed() ||
      !current() ||
      this.messageHeld() ||
      at - this.lastNotice < 1200 ||
      at - this.lastCue < 800
    )
      return;
    this.lastCue = at;
    await this.playCue(id, current);
  }
  private async playCue(id: SoundId, current: () => boolean): Promise<void> {
    const at = this.clock.now();
    const controller = new AbortController();
    this.noticePending?.abort();
    this.noticePending = controller;
    this.pendingKind = id;
    try {
      const clip = await this.read(id, controller.signal);
      if (
        !this.allowed() ||
        !current() ||
        controller.signal.aborted ||
        this.clock.now() - at > 3000
      )
        return;
      this.cue?.stop();
      this.cue = clip.start(false, 0);
      this.cueKind = id;
      this.cueUntil = this.clock.now() + clip.duration * 1000;
      this.cue.fade(id === 'message' ? 0.7 : 0.6, 0.02);
    } catch {
      /* A missing cue must never interrupt reading a message. */
    } finally {
      if (this.noticePending === controller) {
        this.noticePending = null;
        this.pendingKind = null;
      }
    }
  }
  /**
   * The street musician within earshot: `level` how loud he is heard where the person stands, 1
   * at his feet, 0 out of earshot; `next` the piece he plays once the last has ended. While
   * someone listens he plays whole pieces one after another, a breath between them, louder
   * nearer; out of earshot his piece fades away and he plays nothing more until someone comes.
   */
  async busk(level: number, next: () => SoundId): Promise<void> {
    if (this.disposed) return;
    this.busker = next;
    this.busking = Number.isFinite(level) ? Math.max(0, Math.min(1, level)) : 0;
    if (!this.allowed() || this.busking === 0) {
      this.stopPiece(BUSK_FADE);
      return;
    }
    if (this.piece || this.piecePending || this.pieceTimer !== null) {
      this.piece?.fade(this.busking * BUSK_GAIN, 0.3);
      return;
    }
    await this.playPiece();
  }
  private async playPiece(): Promise<void> {
    const next = this.busker;
    if (!next || !this.allowed() || this.busking === 0) return;
    const controller = new AbortController();
    this.piecePending = controller;
    try {
      const clip = await this.read(next(), controller.signal);
      if (!this.allowed() || controller.signal.aborted || this.busking === 0) return;
      this.piece = clip.start(false, 0);
      this.piece.fade(this.busking * BUSK_GAIN, 0.4);
      this.pieceTimer = setTimeout(() => this.pieceEnded(), (clip.duration + BUSK_PAUSE) * 1000);
    } catch {
      /* A piece that cannot be played leaves the square to its market. */
    } finally {
      if (this.piecePending === controller) this.piecePending = null;
    }
  }
  private pieceEnded(): void {
    this.pieceTimer = null;
    this.piece?.stop();
    this.piece = null;
    void this.playPiece();
  }
  private stopPiece(seconds: number): void {
    this.piecePending?.abort();
    this.piecePending = null;
    if (this.pieceTimer !== null) clearTimeout(this.pieceTimer);
    this.pieceTimer = null;
    if (this.piece) {
      this.piece.fade(0, seconds);
      this.piece.stop(seconds);
    }
    this.piece = null;
  }
  destroy(): void {
    if (this.disposed) return;
    this.disable();
    this.disposed = true;
    this.cache.clear();
    this.backend.destroy();
  }
}
