/** Native private HTTP destination: one paid opening, ordered free acknowledgments and explicit close. */
import type { TrainingLiveSegment, TrainingLiveStatus, TrainingReceipt } from '@/types/training';
import { generateUUID } from '@/lib/utils';
import { isAppleMobile, trainingAppleMobileHint } from './support';
import { ApiError } from '@/lib/api-client';
import { getApiCommandErrorCode, onlyBodyFieldInvalid } from '@/lib/api-error';
import type { LiveApi } from './session-controller';
import type { TrainingLiveDestination } from './training-destination';
import { TrainingVoiceEvidence } from './training-evidence';
import { heardText } from './cue-strip';
import {
  personalUsage,
  savedPersonalUsage,
  usageObservation,
  type TrainingConnectionUsage,
  type TrainingPersonalUsage,
} from './training-usage';
import type { LiveFinality, LiveTranscriptRole, TrainingLiveStart } from './types';

export type TrainingVoiceState =
  | 'opening'
  | 'active'
  | 'closing'
  | 'closed'
  | 'uncertain'
  | 'refused';

function finalUsageRefused(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 422 &&
    (getApiCommandErrorCode(error) === 'training_live_usage_invalid' ||
      onlyBodyFieldInvalid(error, 'usage'))
  );
}

interface TrainingVoiceOptions {
  attemptId: string;
  revision: number;
  isCurrent: () => boolean;
  onState: (state: TrainingVoiceState, error?: unknown) => void;
  onAcknowledged: (revision: number) => void;
  onEvidenceFailure: () => void;
  onSettled?: () => void;
  onUsage?: (usage: TrainingPersonalUsage) => void;
}

export class TrainingVoiceSession implements TrainingLiveDestination {
  readonly purpose = 'training';
  private readonly command = generateUUID();
  private readonly closeCommand = generateUUID();
  private api: LiveApi | null = null;
  private connection: TrainingLiveStart | null = null;
  private evidence: TrainingVoiceEvidence | null = null;
  private revision: number;
  private submitted = false;
  private refused = false;
  private joined = false;
  private chain: Promise<void> = Promise.resolve();
  private settlement: Promise<void> | null = null;
  private failure: unknown = null;
  private closeAction: 'pause' | 'stop' | null = null;
  private phase: TrainingVoiceState = 'opening';
  private observation: TrainingConnectionUsage | null = null;
  private usageRefused = false;
  private reporting = false;

  get attemptId(): string {
    return this.options.attemptId;
  }
  get opened(): TrainingLiveStart | null {
    return this.connection;
  }

  get settled(): boolean {
    return this.phase === 'closed' || this.phase === 'refused';
  }

  constructor(private readonly options: TrainingVoiceOptions) {
    this.revision = options.revision;
  }

  async open(api: LiveApi): Promise<TrainingLiveStart> {
    if (this.submitted || !this.options.isCurrent())
      throw new Error('training_live_connection_spent');
    this.submitted = true;
    this.api = api;
    this.notify('opening');
    try {
      // An iPad presenting a desktop Mac identity still takes the WebRTC wire.
      const appleHint = trainingAppleMobileHint();
      const result = await api.post<TrainingLiveStart>(
        `/training/attempts/${this.options.attemptId}/live`,
        {
          command_id: this.command,
          revision: this.revision,
          audio_transport: (appleHint ?? isAppleMobile()) ? 'webrtc' : 'websocket',
        }
      );
      if (
        result.purpose !== 'training' ||
        result.attempt_id !== this.options.attemptId ||
        result.session_id.replaceAll('-', '') !== this.command.replaceAll('-', '')
      ) {
        throw new Error('training_live_destination_mismatch');
      }
      this.connection = result;
      this.revision = result.revision;
      this.evidence = new TrainingVoiceEvidence(
        result.turn_text_max_chars,
        result.expression === 'cues' ? heardText : undefined
      );
      if (!this.options.isCurrent()) {
        await this.close('pause');
        throw new Error('training_unavailable');
      }
      return result;
    } catch (error) {
      this.refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
      this.notify('uncertain', error);
      throw error;
    }
  }

  ready(): void {
    this.notify('active');
  }

  /** Periodic observations survive a page loss; a failed readout is retried cumulatively. */
  async reportUsage(observation: TrainingConnectionUsage): Promise<void> {
    if (this.reporting || this.joined || !this.api || !this.connection || !this.options.isCurrent())
      return;
    this.reporting = true;
    try {
      await this.api.post(`/training/live/${this.command}/usage`, {
        generation: this.connection.generation,
        observation: usageObservation(observation),
      });
    } catch {
      // The final close carries these same cumulative counters. Never interrupt paid audio.
    } finally {
      this.reporting = false;
    }
  }

  transcript(role: LiveTranscriptRole, text: string): void {
    this.evidence?.transcript(role, text);
  }
  audio(): void {
    this.evidence?.audio();
  }
  played(): void {
    this.evidence?.played();
  }
  playbackDrained(): void {
    this.evidence?.playbackDrained();
  }
  turn(finality: LiveFinality): void {
    this.enqueue(this.evidence?.seal(finality) ?? []);
  }
  interrupt(): void {
    this.enqueue(this.evidence?.seal('connection_end', true) ?? []);
  }

  private enqueue(segments: TrainingLiveSegment[]): void {
    if (segments.length === 0) return;
    const command_id = generateUUID();
    this.chain = this.chain.then(async () => {
      if (this.failure || !this.api || !this.connection) return;
      // The request is made once. Uncertain observations never become invented acknowledgments.
      try {
        const receipt = await this.api.post<TrainingReceipt>(
          `/training/live/${this.command}/evidence`,
          {
            command_id,
            revision: this.revision,
            generation: this.connection.generation,
            segments,
          }
        );
        this.revision = receipt.revision;
        if (this.options.isCurrent()) this.options.onAcknowledged(receipt.revision);
      } catch (error) {
        this.failure = error;
        this.notify('uncertain', error);
        this.options.onEvidenceFailure();
      }
    });
  }

  async close(action: 'pause' | 'stop', observation?: TrainingConnectionUsage): Promise<void> {
    this.observation ??= observation ?? null;
    this.joined = true;
    this.closeAction ??= action;
    this.turn('connection_end');
    await this.settle(this.connection?.generation ?? null);
  }

  async recover(): Promise<void> {
    // A status read cannot stand in for joining this browser's transport.
    if (this.connection && !this.joined) return;
    await this.settle(null);
  }
  closeUnconfirmed(error: unknown): void {
    this.turn('connection_end');
    this.evidence = null;
    this.notify('uncertain', error);
  }

  private settle(generation: number | null): Promise<void> {
    // Stop, departure and manual recovery share the close after the final evidence write.
    this.settlement ??= this.chain
      .then(() => this.settleOnce(generation))
      .finally(() => {
        this.settlement = null;
      });
    return this.settlement;
  }

  private async settleOnce(generation: number | null): Promise<void> {
    const api = this.api;
    if (!api || !this.submitted) {
      this.notify('closed');
      return;
    }
    this.closeAction ??= 'pause';
    this.notify('closing');
    try {
      const result = await this.settleJoined(api, generation);
      this.publishUsage(result);
      this.notify(result.phase === 'closed' ? 'closed' : 'uncertain', this.failure);
    } catch (error) {
      this.notify(
        this.refused && error instanceof ApiError && error.status === 404 ? 'refused' : 'uncertain',
        error
      );
    } finally {
      this.evidence = null;
    }
  }

  private notify(state: TrainingVoiceState, error?: unknown): void {
    this.phase = state;
    if (this.settled) this.options.onSettled?.();
    if (this.options.isCurrent()) this.options.onState(state, error);
  }

  private async settleJoined(api: LiveApi, generation: number | null): Promise<TrainingLiveStatus> {
    const path = `/training/live/${this.command}`;
    const state =
      generation === null || this.usageRefused ? await api.get<TrainingLiveStatus>(path) : null;
    if (state?.phase === 'closed') return state;
    const command = {
      command_id: this.closeCommand,
      generation: this.connection?.generation ?? state?.generation,
      action: this.closeAction,
      transport_joined: true,
      provider_conversation_id: this.observation?.conversationId ?? null,
    };
    const send = (usage: ReturnType<typeof usageObservation> | null) =>
      api.post<TrainingLiveStatus>(`${path}/close`, { ...command, usage });
    if (!this.observation || this.usageRefused) return send(null);
    try {
      return await send(usageObservation(this.observation));
    } catch (error) {
      if (!finalUsageRefused(error)) throw error;
    }
    this.usageRefused = true;
    // A vendor bill can fail validation after the close committed. Read its receipt first.
    const current = await api.get<TrainingLiveStatus>(path);
    return current.phase === 'closed' ? current : send(null);
  }

  private publishUsage(result: TrainingLiveStatus): void {
    if (result.phase !== 'closed' || !this.connection || !this.options.isCurrent()) return;
    if (this.usageRefused && !result.personal_usage && !result.vendor_bill) return;
    this.options.onUsage?.(
      result.personal_usage
        ? savedPersonalUsage(result.personal_usage)
        : personalUsage(
            this.connection,
            this.usageRefused ? null : this.observation,
            result.vendor_bill ?? null
          )
    );
  }
}
