/** Historical portraits paint once; they own no clock or live subscriptions. */
import { createEyeRig, type RigPose } from './runtime';
import type { RigCharacterId } from './acting-profile';
import type { CreateRigWriter } from './writer';

export function bindStaticPortrait(
  element: HTMLElement,
  createWriter: CreateRigWriter,
  pose: RigPose,
  characterId?: RigCharacterId
) {
  const rig = createEyeRig({ initial: pose, characterId, reducedMotion: true });
  const writer = createWriter(element);
  const wake = () => {
    rig.settle();
    writer.write(rig.values());
  };
  wake();
  return { rig, wake, dispose: () => writer.dispose() };
}
