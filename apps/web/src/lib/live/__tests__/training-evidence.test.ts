import { describe, expect, it } from 'vitest';
import { TrainingVoiceEvidence } from '../training-evidence';
import { heardText } from '../cue-strip';

describe('private native caption evidence', () => {
  it('recognizes consecutive native replies whose audio drained before the quiet boundary', () => {
    const evidence = new TrainingVoiceEvidence(100);
    for (const text of ['First reply.', 'Second reply.']) {
      evidence.transcript('assistant', text);
      evidence.audio();
      evidence.played();
      evidence.playbackDrained();
      expect(evidence.seal('client_quiet')[0]).toMatchObject({ text, playback: 'played' });
    }
  });
  it('removes performed voice cues only from the complete actor caption, keeping the person’s brackets', () => {
    const evidence = new TrainingVoiceEvidence(100, heardText);
    evidence.transcript('assistant', '[friend');
    evidence.transcript('assistant', 'ly] Let us share it.');
    evidence.transcript('user', 'Keep [my note].');
    expect(evidence.seal('provider_turn_complete').map(row => row.text)).toEqual([
      'Keep [my note].',
      'Let us share it.',
    ]);
  });
  it('keeps client quiet distinct from provider finality and unknown playback', () => {
    const evidence = new TrainingVoiceEvidence(100);
    evidence.transcript('user', 'Please ');
    evidence.transcript('user', 'wait.');
    evidence.audio();
    evidence.transcript('assistant', 'How long?');
    const reports = evidence.seal('client_quiet');
    expect(reports).toMatchObject([
      {
        sequence: 1,
        speaker: 'person',
        text: 'Please wait.',
        status: 'complete',
        finality: 'client_quiet',
        playback: 'unknown',
      },
      {
        sequence: 2,
        speaker: 'actor',
        text: 'How long?',
        status: 'complete',
        finality: 'client_quiet',
        playback: 'unknown',
      },
    ]);
    expect(reports[0].segment_id).not.toBe(reports[1].segment_id);
    expect(evidence.seal('connection_end')).toEqual([]);
  });
  it('does not invent a caption for played audio, or complete an interrupted fragment', () => {
    const evidence = new TrainingVoiceEvidence(100);
    evidence.audio();
    evidence.played();
    expect(evidence.seal('provider_turn_complete')).toMatchObject([
      { sequence: 1, text: '', status: 'missing', playback: 'played' },
    ]);
    evidence.playbackDrained();
    evidence.audio();
    evidence.transcript('assistant', 'But I');
    expect(evidence.seal('connection_end', true)).toMatchObject([
      { sequence: 2, text: 'But I', status: 'interrupted', playback: 'not_played' },
    ]);
  });
  it('states local text cuts and unfinished connection-end words', () => {
    const evidence = new TrainingVoiceEvidence(5);
    evidence.transcript('user', 'Too long');
    expect(evidence.seal('provider_turn_complete')[0]).toMatchObject({
      text: 'Too l',
      status: 'partial',
    });
    evidence.transcript('user', 'Wait');
    expect(evidence.seal('connection_end')[0]).toMatchObject({ text: 'Wait', status: 'partial' });
  });
  it('never attributes delayed playback of an earlier sealed turn to the following turn', () => {
    const evidence = new TrainingVoiceEvidence(100);
    evidence.audio();
    expect(evidence.seal('provider_turn_complete')[0].playback).toBe('unknown');
    evidence.audio();
    evidence.transcript('assistant', 'The next reply');
    evidence.played();
    expect(evidence.seal('provider_turn_complete')[0].playback).toBe('unknown');
    evidence.playbackDrained();
    evidence.audio();
    evidence.played();
    expect(evidence.seal('provider_turn_complete')[0].playback).toBe('played');
  });
});
