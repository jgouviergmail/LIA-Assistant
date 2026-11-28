'use client';

import { useLiveHoldsMicrophone } from '@/stores/liveStore';
import { useRadioHoldsAudio } from '@/stores/radioStore';
import { useMeetingIsCapturing } from '@/stores/meetingRecorderStore';
import { useVoiceModeStore } from '@/stores/voiceModeStore';
import { useEyesSignalsStore } from '@/stores/eyesSignalsStore';

/** Ambient sound yields to the same active voice, radio and recording owners everywhere. */
export function useAmbientAudioPriority(): boolean {
  const live = useLiveHoldsMicrophone();
  const radio = useRadioHoldsAudio();
  const meeting = useMeetingIsCapturing();
  const listening = useVoiceModeStore(state => state.isEnabled);
  const speaking = useEyesSignalsStore(state => state.audioPlaying);
  return live || radio || meeting || listening || speaking;
}
