/** Caption observations stay distinct from generated audio and what the player actually played. */
import type { TrainingLiveSegment } from '@/types/training';
import { generateUUID } from '@/lib/utils';
import type { LiveFinality, LiveTranscriptRole } from './types';

interface Caption {
  text: string;
  cut: boolean;
}
const blank = (): Caption => ({ text: '', cut: false });

export class TrainingVoiceEvidence {
  private person = blank();
  private actor = blank();
  private hasAudio = false;
  private playbackPending = false;
  private heard = false;
  private earlierPlaybackPending = false;
  private sequence = 0;

  constructor(
    private readonly maxChars: number,
    private readonly actorWords: (text: string) => string = text => text
  ) {}

  transcript(role: LiveTranscriptRole, text: string): void {
    const caption = role === 'user' ? this.person : this.actor;
    const whole = caption.text + text;
    caption.cut ||= whole.length > this.maxChars;
    caption.text = whole.slice(0, this.maxChars);
  }

  audio(): void {
    this.hasAudio = true;
    this.playbackPending = true;
  }
  played(): void {
    if (this.hasAudio && !this.earlierPlaybackPending) this.heard = true;
  }
  playbackDrained(): void {
    this.earlierPlaybackPending = false;
    this.playbackPending = false;
  }

  seal(finality: LiveFinality, interrupted = false): TrainingLiveSegment[] {
    const reports: TrainingLiveSegment[] = [];
    this.actor.text = this.actorWords(this.actor.text);
    if (this.person.text) reports.push(this.report('person', this.person, finality, false));
    if (this.actor.text || this.hasAudio)
      reports.push(this.report('actor', this.actor, finality, interrupted));
    this.earlierPlaybackPending ||= this.playbackPending;
    this.person = blank();
    this.actor = blank();
    this.hasAudio = this.heard = this.playbackPending = false;
    return reports;
  }

  private report(
    speaker: 'person' | 'actor',
    caption: Caption,
    finality: LiveFinality,
    interrupted: boolean
  ): TrainingLiveSegment {
    const status = !caption.text
      ? 'missing'
      : interrupted
        ? 'interrupted'
        : caption.cut || finality === 'connection_end'
          ? 'partial'
          : 'complete';
    return {
      segment_id: generateUUID(),
      sequence: ++this.sequence,
      speaker,
      text: caption.text,
      status,
      finality,
      playback:
        speaker === 'person' || !this.hasAudio
          ? 'unknown'
          : this.heard
            ? 'played'
            : interrupted && !this.earlierPlaybackPending
              ? 'not_played'
              : 'unknown',
    };
  }
}
