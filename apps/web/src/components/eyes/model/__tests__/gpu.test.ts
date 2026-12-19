import { describe, expect, it } from 'vitest';
import { restChannelValues } from '../../rig/channels';
import { createComposer } from '../composer';
import { BODY_FRAMING, viewOf, widest } from '../framing';
import { createModelGpu } from '../gpu';
import { linearColour, paintTables, PROP_KINDS, PROP_PAINTS } from '../prop-paints';
import { STILL_STAGE } from '../scene/stage';
import { BODY_FRAGMENT, bodyVertex } from '../shaders/body';
import { PROPS_FRAGMENT, propsVertex } from '../shaders/props';
import { modelGraphics } from './graphics';
import { publishedBody, publishedProps } from './published';

const body = publishedBody(),
  props = publishedProps();

/** Every uniform and attribute a program declares. */
const declared = (kind: 'uniform' | 'attribute', ...sources: string[]) =>
  new Set(
    sources.flatMap(source =>
      [...source.matchAll(new RegExp(`${kind} \\w+ ([^;]+);`, 'g'))].flatMap(match =>
        match[1].split(',').map(name => name.trim().replace(/\[.*\]$/, ''))
      )
    )
  );

function drawnWith(weather: Partial<ReturnType<typeof restChannelValues>>) {
  const gl = modelGraphics();
  const gpu = createModelGpu(gl, body)!;
  const composer = createComposer(body.header);
  const values = { ...restChannelValues(), ...weather };
  composer.compose({ values, stage: STILL_STAGE, mark: null, accessory: null }, true);
  return { gl, gpu, composer, picture: composer.picture(435, 435, BODY_FRAMING) };
}

describe('the two programs of a 3D companion', () => {
  it('are given a value for everything they declare', () => {
    const { gl, gpu, picture } = drawnWith({ weatherRain: 0.7 });
    gpu.addProps(props);
    gpu.draw(picture);
    const given = new Set(
      [gl.uniform1f, gl.uniform2fv, gl.uniform4fv].flatMap(set =>
        set.mock.calls.map(([at]) => at.name)
      )
    );
    const sources = [
      [bodyVertex(body.header.bones.length), BODY_FRAGMENT],
      [propsVertex(props.header.materials.length), PROPS_FRAGMENT],
    ];
    for (const pair of sources)
      for (const name of declared('uniform', ...pair)) expect(given).toContain(name);
    const fed = new Set(gl.getAttribLocation.mock.calls.map(call => String(call.at(1))));
    for (const pair of sources)
      for (const name of declared('attribute', ...pair)) expect(fed).toContain(name);
  });

  it('read as many bones and paints as the files hold', () => {
    expect(bodyVertex(15)).toContain('uBones[45]');
    expect(propsVertex(25)).toContain('uColours[25]');
    // A phone guarantees 128 vectors to a vertex program: bones, then paints, stay well under.
    expect(body.header.bones.length * 3).toBeLessThan(100);
    expect(props.header.materials.length * 2).toBeLessThan(100);
  });

  it('lay clear things over solid ones, and leave the card as they found it', () => {
    const { gl, gpu, picture } = drawnWith({ weatherRain: 0.7, ambientDrop: 0.2 });
    gpu.addProps(props);
    const order: string[] = [];
    const part = (first: number) =>
      Object.entries(props.header.parts).find(([, [from]]) => from * 2 === first)![0];
    gl.drawElements.mockImplementation((_mode, _count, _type, first) => order.push(part(first)));
    gl.enable.mockImplementation(cap => cap === gl.BLEND && order.push('clear'));
    gl.disable.mockImplementation(cap => cap === gl.BLEND && order.push('solid'));
    gpu.draw(picture);
    const turn = order.indexOf('clear');
    expect(order.slice(1, turn)).toEqual(
      expect.arrayContaining(['umbrella-canopy', 'umbrella-mast', 'cloud'])
    );
    expect(order.slice(1, turn)).not.toContain('drop');
    expect(order.slice(turn)).toContain('drop');
    expect(order.at(-1)).toBe('solid');
    expect(gl.depthMask.mock.calls).toEqual([[false], [true]]);
  });

  it('draws the body alone until the props are there, and takes them once', () => {
    const { gl, gpu, picture } = drawnWith({ weatherSnow: 1 });
    gpu.draw(picture);
    expect(gl.drawElements).toHaveBeenCalledTimes(1);
    expect(gpu.addProps(props)).toBe(true);
    const programs = gl.createProgram.mock.calls.length;
    expect(gpu.addProps(props)).toBe(true);
    expect(gl.createProgram).toHaveBeenCalledTimes(programs);
    gpu.draw(picture);
    expect(gl.drawElements.mock.calls.length).toBeGreaterThan(10);
    gpu.dispose();
    expect(gl.deleteProgram).toHaveBeenCalledTimes(2);
    expect(gl.deleteBuffer).toHaveBeenCalledTimes(4);
  });

  it('answers « no » when the card refuses a program or a buffer, and keeps nothing', () => {
    const noProgram = modelGraphics();
    noProgram.createProgram.mockReturnValue(null);
    expect(createModelGpu(noProgram, body)).toBeNull();
    const noBuffer = modelGraphics();
    noBuffer.createBuffer.mockReturnValue(null);
    expect(createModelGpu(noBuffer, body)).toBeNull();
    expect(noBuffer.deleteProgram).toHaveBeenCalledTimes(1);
    const later = modelGraphics();
    const gpu = createModelGpu(later, body)!;
    later.getProgramParameter.mockReturnValue(false);
    expect(gpu.addProps(props)).toBe(false);
  });
});

describe('what the programs are told', () => {
  it('the framing: its centre and its half sizes, the body at its true size', () => {
    const view = viewOf(new Float32Array(4), BODY_FRAMING);
    expect(view[0]).toBeCloseTo(0, 6);
    expect(view[1]).toBeCloseTo(1.1753, 4);
    expect(1 / view[2]).toBeCloseTo(1.7526, 4);
    const wide = widest(BODY_FRAMING, { left: -2, right: 1, top: -3, bottom: 0 });
    expect(wide).toEqual({ left: -2, right: 1.7, top: -3, bottom: 1.7 });
  });

  it('the paints: light, not web colours, and the kind of each matter', () => {
    expect(linearColour('#ffffff')).toEqual([1, 1, 1]);
    expect(linearColour('#000000')).toEqual([0, 0, 0]);
    expect(linearColour('#808080')[0]).toBeCloseTo(0.2159, 4);
    const { colours, turned } = paintTables(['wool', 'ice']);
    expect(colours[3]).toBe(PROP_KINDS.wool);
    expect(colours[7]).toBe(PROP_KINDS.ice);
    expect(turned[7]).toBeCloseTo(PROP_PAINTS.ice.gloss, 6);
    expect(() => paintTables(['velvet'])).toThrow('no paint for the material velvet');
  });
});
