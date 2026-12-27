import { describe, expect, it } from 'vitest';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import { castOf, type Wearer } from '../cast';
import { linearColour } from '../colour';
import { createComposer } from '../composer';
import { BODY_FRAMING, viewOf, widest } from '../framing';
import { createModelGpu, MOST_PROP_MATERIALS, whenMade } from '../gpu';
import { paintTables, PROP_KINDS, PROP_PAINTS } from '../prop-paints';
import { createDrawList, frameAt } from '../scene/draws';
import { bodyVertex } from '../shaders/body';
import { propsVertex } from '../shaders/props';
import { frames, modelGraphics, refusing, slowCard } from './graphics';
import {
  BIP,
  EVERY_BODY,
  EVERYONE,
  nameOf,
  publishedBody,
  publishedGarments,
  publishedProps,
} from './published';

const weather = publishedProps('weather'),
  theatre = publishedProps('theatre');

/** Every uniform and attribute the programs a context was given declare. */
function declared(gl: ReturnType<typeof modelGraphics>, kind: 'uniform' | 'attribute') {
  const sources = gl.shaderSource.mock.calls.map(([, source]) => source);
  return new Set(
    sources.flatMap(source =>
      [...source.matchAll(new RegExp(`^\\s*${kind} \\w+ ([^;]+);`, 'gm'))].flatMap(match =>
        match[1].split(',').map(name => name.trim().replace(/\[.*\]$/, ''))
      )
    )
  );
}

function drawnWith(values: Partial<ChannelValues>, wearer: Wearer = BIP) {
  const gl = modelGraphics();
  const body = publishedBody(wearer),
    cast = castOf(wearer);
  const gpu = createModelGpu(gl, body, cast.look)!;
  const composer = createComposer(body, cast);
  composer.compose(
    {
      values: { ...restChannelValues(), ...values },
      travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
      mark: null,
      accessory: null,
      elapsed: 16,
    },
    true
  );
  return { gl, gpu, composer, body, picture: composer.picture(435, 435, BODY_FRAMING) };
}

describe('the programs of a 3D companion', () => {
  it.each(EVERYONE.map(one => [nameOf(one), one] as const))(
    '%s is given a value for everything its programs declare',
    (_name, wearer) => {
      const { gl, gpu, picture } = drawnWith({ weatherRain: 0.7 }, wearer);
      gpu.addProps(weather);
      gpu.draw(picture);
      const given = new Set(
        [gl.uniform1f, gl.uniform2fv, gl.uniform3fv, gl.uniform4fv].flatMap(set =>
          set.mock.calls.map(([at]) => at.name)
        )
      );
      const uniforms = declared(gl, 'uniform');
      expect(uniforms.size).toBeGreaterThan(20);
      for (const name of uniforms) expect(given, name).toContain(name);
      const fed = new Set(gl.getAttribLocation.mock.calls.map(call => String(call.at(1))));
      for (const name of declared(gl, 'attribute')) expect(fed, name).toContain(name);
    }
  );

  it('read as many bones and paints as the files hold, within what a phone guarantees', () => {
    expect(bodyVertex(15, 9, false)).toContain('uBones[45]');
    expect(propsVertex(MOST_PROP_MATERIALS)).toContain(`uColours[${MOST_PROP_MATERIALS}]`);
    // A phone guarantees 128 vectors to a vertex program: bones, then paints, stay well under.
    for (const wearer of EVERY_BODY) {
      const { header } = publishedBody(wearer);
      const vectors = header.bones.length * 3 + header.materials.length * 3;
      expect(vectors, nameOf(wearer)).toBeLessThan(110);
    }
    // One program draws every file of props: it holds the paints of the richest.
    expect(MOST_PROP_MATERIALS * 2).toBeLessThan(100);
    for (const { header } of [weather, theatre, ...EVERY_BODY.map(publishedGarments)])
      expect(header.materials.length).toBeLessThanOrEqual(MOST_PROP_MATERIALS);
  });

  it('lay clear things over solid ones, and leave the card as they found it', () => {
    const { gl, gpu, picture } = drawnWith({ weatherRain: 0.7, ambientDrop: 0.2 });
    gpu.addProps(weather);
    const order: string[] = [];
    const part = (first: number) =>
      Object.entries(weather.header.parts).find(([, [from]]) => from * 2 === first)?.[0] ?? 'body';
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

  it('draws the body alone until the props are there, and takes each file once', () => {
    const { gl, gpu, picture } = drawnWith({ weatherSnow: 1 });
    gpu.draw(picture);
    expect(gl.drawElements).toHaveBeenCalledTimes(1);
    expect(gl.createProgram).toHaveBeenCalledTimes(1);
    gpu.addProps(weather);
    const buffers = gl.createBuffer.mock.calls.length;
    gpu.addProps(weather);
    expect(gl.createBuffer).toHaveBeenCalledTimes(buffers);
    gpu.addProps(theatre);
    expect(gl.createBuffer).toHaveBeenCalledTimes(buffers + 2);
    // one program for the body, one for everything around it
    expect(gl.createProgram).toHaveBeenCalledTimes(2);
    gpu.draw(picture);
    expect(gl.drawElements.mock.calls.length).toBeGreaterThan(10);
    gpu.dispose();
    expect(gl.deleteProgram).toHaveBeenCalledTimes(2);
    expect(gl.deleteBuffer).toHaveBeenCalledTimes(6);
  });

  it('are made beside the page where a browser can, and never waited for', () => {
    const gl = modelGraphics(),
      card = slowCard(gl);
    const gpu = createModelGpu(gl, publishedBody(), castOf(BIP).look)!;
    gpu.addProps(weather);
    // A browser makes beside the page only what it is given once it has been asked to.
    const [asked] = gl.getExtension.mock.invocationCallOrder;
    expect(asked).toBeLessThan(gl.linkProgram.mock.invocationCallOrder[0]);
    expect(gl.getExtension).toHaveBeenCalledWith('KHR_parallel_shader_compile');
    expect([gpu.pending, gpu.drawable]).toEqual([true, false]);
    // Each of these would make the page wait for the card.
    const linked = gl.getProgramParameter.mock.calls.filter(([, what]) => what === gl.LINK_STATUS);
    expect(linked).toEqual([]);
    expect(gl.getUniformLocation).not.toHaveBeenCalled();
    expect(gl.getAttribLocation).not.toHaveBeenCalled();
    card.done();
    expect([gpu.pending, gpu.drawable]).toEqual([false, true]);
  });

  it('are asked for at once where a browser cannot say, as it always could', () => {
    const gl = modelGraphics();
    gl.getExtension.mockReturnValue(null);
    const gpu = createModelGpu(gl, publishedBody(), castOf(BIP).look)!;
    expect([gpu.pending, gpu.drawable]).toEqual([false, true]);
  });

  it('say when they are made, to whoever still wants them', async () => {
    const gl = modelGraphics(),
      card = slowCard(gl);
    const gpu = createModelGpu(gl, publishedBody(), castOf(BIP).look)!;
    const told: string[] = [];
    let wanted = true;
    whenMade(
      gpu,
      () => true,
      () => told.push('kept')
    );
    whenMade(
      gpu,
      () => wanted,
      () => told.push('gone')
    );
    await frames(() => false, 5);
    expect(told).toEqual([]);
    wanted = false;
    card.done();
    await frames(() => told.length > 0);
    expect(told).toEqual(['kept']);
    // what is made is said at once
    whenMade(
      gpu,
      () => true,
      () => told.push('at once')
    );
    expect(told).toEqual(['kept', 'at once']);
  });

  it('shows the right side of a thing seen in a mirror, and puts the card back', () => {
    const { gl, gpu, picture } = drawnWith({});
    gpu.addProps(theatre);
    const props = createDrawList();
    const straight = props.add('mug'),
      mirrored = props.add('mug');
    for (const draw of [straight, mirrored])
      frameAt(draw.place, picture.props.draws[0]?.place ?? identityRows(), [0, 0, 0], [0, 0, 0], 1);
    for (let i = 0; i < 4; i += 1) mirrored.place[i] *= -1;
    gpu.draw({ ...picture, props });
    expect(gl.frontFace.mock.calls.flat().slice(0, 3)).toEqual([gl.CCW, gl.CW, gl.CCW]);
  });

  it('answers « no » when the card refuses a program or a buffer, and keeps nothing', () => {
    const body = publishedBody(),
      { look } = castOf(BIP);
    const noProgram = modelGraphics();
    noProgram.createProgram.mockReturnValue(null);
    expect(createModelGpu(noProgram, body, look)).toBeNull();
    const noBuffer = modelGraphics();
    noBuffer.createBuffer.mockReturnValue(null);
    expect(createModelGpu(noBuffer, body, look)).toBeNull();
    expect(noBuffer.deleteProgram).toHaveBeenCalledTimes(1);
    const refused = modelGraphics();
    refusing(refused);
    const never = createModelGpu(refused, body, look)!;
    expect([never.pending, never.drawable]).toEqual([false, false]);
  });

  it('draws the body alone when the card refuses what surrounds it', () => {
    const { gl, gpu, picture } = drawnWith({ weatherRain: 0.7 });
    expect(gpu.drawable).toBe(true);
    refusing(gl);
    gpu.addProps(weather);
    expect([gpu.pending, gpu.drawable]).toEqual([false, true]);
    gl.drawElements.mockClear();
    gpu.draw(picture);
    expect(gl.drawElements).toHaveBeenCalledTimes(1);
  });
});

const identityRows = () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]);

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
