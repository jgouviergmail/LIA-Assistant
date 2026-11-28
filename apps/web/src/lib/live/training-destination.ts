/** Private destination contract for the native controller. It offers no chat or tool door. */
import type { LiveApi } from './session-controller';
import type { LiveFinality, LiveTranscriptRole, TrainingLiveStart } from './types';
import type { TrainingConnectionUsage } from './training-usage';

export interface TrainingLiveDestination {
  readonly purpose: 'training';
  open(api: LiveApi): Promise<TrainingLiveStart>;
  ready(): void;
  transcript(role: LiveTranscriptRole, text: string): void;
  audio(): void;
  played(): void;
  playbackDrained(): void;
  turn(finality: LiveFinality): void;
  interrupt(): void;
  /** Called only once local capture and transport have joined. */
  close(action: 'pause' | 'stop', observation?: TrainingConnectionUsage): Promise<void>;
  closeUnconfirmed(error: unknown): void;
  /** Reconcile an uncertain opening using reads and free closure only. */
  recover(): Promise<void>;
}
