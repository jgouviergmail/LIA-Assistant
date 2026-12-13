import { describe, expect, it, vi } from 'vitest';
import { createPhysicalPropWriter } from '../physical-prop-writer';
import { restChannelValues } from '../../rig/channels';
function host(style = 'billes', character = 'boulon') {
  const root = document.createElement('span');
  root.dataset.style = style;
  root.dataset.volumeCharacter = character;
  root.dataset.volumeVariant = 'female';
  root.dataset.volumeReady = 'true';
  root.style.setProperty('--eye-w', '.425em');
  root.style.setProperty('--eye-gap', '.06em');
  root.style.setProperty('--avatar-crown-y', '-1.203%');
  root.style.setProperty('--avatar-face-y', '43%');
  root.style.setProperty('--avatar-accessory-scale', '.9');
  document.body.append(root);
  return root;
}
const tokens = ['--volume-tear-transform', '--volume-sweat-transform', '--volume-heat-transform'];
describe('facial props share the native anatomical projection', () => {
  it.each(['male', 'female'])(
    'keeps Oscar %s facial props anchored beside the fixed sockets',
    variant => {
      const root = host('billes', 'oscar');
      root.dataset.volumeVariant = variant;
      root.style.setProperty('--eye-w', '.385em');
      root.style.setProperty('--eye-gap', '.075em');
      root.style.setProperty('--avatar-face-y', variant === 'female' ? '35.4%' : '33.6%');
      const writer = createPhysicalPropWriter(root);
      for (const direction of [-1.3, 1.3]) {
        const pose = { ...restChannelValues(), headYaw: direction, headPitch: -direction };
        writer.write(pose);
        const registered = tokens.map(token => root.style.getPropertyValue(token));
        writer.write({
          ...pose,
          gazeX: -direction,
          gazeY: direction,
          txL: direction,
          txR: -direction,
          tyL: -direction,
          tyR: direction,
        });
        expect(tokens.map(token => root.style.getPropertyValue(token))).toEqual(registered);
      }
      writer.dispose();
      root.remove();
    }
  );

  it('has exact neutral transforms, moves facial props with the head and with gaze/eye travel', () => {
    const root = host(),
      writer = createPhysicalPropWriter(root),
      rest = restChannelValues();
    writer.write(rest);
    for (const token of tokens)
      expect(root.style.getPropertyValue(token)).toBe(
        'translate(0em, 0em) matrix(1, 0, 0, 1, 0, 0)'
      );
    writer.write({ ...rest, headYaw: 1, headPitch: -0.7 });
    const tear = root.style.getPropertyValue(tokens[0]);
    expect(tear).not.toBe('translate(0em, 0em) matrix(1, 0, 0, 1, 0, 0)');
    writer.write({ ...rest, headYaw: 1, headPitch: -0.7, gazeX: 1, txL: 0.06, tyR: 0.08 });
    expect(root.style.getPropertyValue(tokens[0])).not.toBe(tear);
    const queries = vi.spyOn(root, 'querySelectorAll');
    writer.write(rest);
    expect(queries).not.toHaveBeenCalled();
    writer.dispose();
    for (const token of tokens) expect(root.style.getPropertyValue(token)).toBe('');
  });
  it('clears on fallback and reacquires static geometry after style/gender changes without a clock', () => {
    const root = host(),
      writer = createPhysicalPropWriter(root),
      raf = vi.spyOn(window, 'requestAnimationFrame');
    writer.write({ ...restChannelValues(), headYaw: 1 });
    root.dataset.volumeReady = 'false';
    writer.write(restChannelValues());
    for (const token of tokens) expect(root.style.getPropertyValue(token)).toBe('');
    root.dataset.style = 'billes';
    root.dataset.volumeVariant = 'female';
    root.dataset.volumeCharacter = 'bip';
    root.dataset.volumeReady = 'true';
    writer.write(restChannelValues());
    expect(root.style.getPropertyValue(tokens[0])).toContain('matrix(1, 0, 0, 1');
    writer.write({ ...restChannelValues(), headYaw: 1 });
    expect(root.style.getPropertyValue(tokens[0])).not.toContain('matrix(1, 0, 0, 1');
    writer.reset();
    for (const token of tokens) expect(root.style.getPropertyValue(token)).toBe('');
    expect(raf).not.toHaveBeenCalled();
    writer.dispose();
    raf.mockRestore();
  });
  it('reads monitor scaled eye geometry while its rigid screen and props turn together', () => {
    const root = host('cozmo', 'monitor');
    root.style.setProperty('--monitor-face-scale', '.42');
    const writer = createPhysicalPropWriter(root);
    writer.write({ ...restChannelValues(), headYaw: 1 });
    expect(root.style.getPropertyValue(tokens[1])).toContain('matrix');
    root.dataset.volumeReady = 'false';
    writer.write(restChannelValues());
    expect(root.style.getPropertyValue(tokens[1])).toBe('');
    writer.dispose();
  });
  it('leaves the frost crown to its own garment around the head', () => {
    // The crown is no prop seated at one point of the surface any more: its ring
    // turns with the head as a whole (`crown-wrap.ts`, ADR-294 2026-12-08).
    const root = host('billes', 'oscar');
    const writer = createPhysicalPropWriter(root);
    writer.write({ ...restChannelValues(), headYaw: 0.8, headPitch: -0.6, weatherFreezing: 1 });
    expect(root.style.getPropertyValue(tokens[0])).toContain('matrix');
    expect(root.style.getPropertyValue('--volume-crown-transform')).toBe('');
    writer.dispose();
  });
});
