#!/usr/bin/env node
/**
 * Films the companion's eyes: every conversation state, every gesture, every mood and every scene
 * of the device's own engine, frame by frame (owner request 2026-12-19: the landing's companion
 * chapter shows « l'ensemble des expressions et scènes » as its picture).
 *
 * The engine is the browser simulator's (tools/sim/build.sh writes `out/companion-sim.wasm`): the
 * firmware's eyes, notices, dot, clock and panel brightness, compiled to WebAssembly. Nothing is
 * filmed off a screen: each frame is computed for a fixed step, read from the panel's memory
 * (RGB565, high byte first, as the device sends it), dimmed by the panel's own brightness, and
 * piped to ffmpeg. The same seed gives the same film.
 *
 * Usage: node render-video.mjs <engine.wasm> <output directory> <language code>...
 * Writes, per language, `companion-eyes.<language>.webm` (VP9), `.mp4` (H.264) and
 * `companion-eyes.<language>.webp` (the poster), and `companion-eyes.json`, the record of the
 * engine and the film they were made from.
 */

import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const FPS = 30;
const STEP_US = Math.round(1_000_000 / FPS);
const SEED = 0x11a5eed;
/** The poster: the eyes full of hearts, this long into the first « love » the film shows. */
const POSTER_SCENE = 'love';
const POSTER_DELAY_FRAMES = 24;

const TABLE = { states: 0, events: 1, scenes: 2, expressions: 3, restScenes: 4 };
const STATUS = { state: 0, restScene: 1, reactionScene: 2, expression: 3, drowsy: 4, asleep: 5 };
const MOOD = { pleasure: 0, arousal: 1 };

const [, , wasmPath, outDir, ...languages] = process.argv;
if (!wasmPath || !outDir || languages.length === 0) {
  console.error('usage: node render-video.mjs <engine.wasm> <output directory> <language>...');
  process.exit(2);
}

const wasm = readFileSync(wasmPath);

/** A small seeded generator, so that the voices in the film are the same at every run. */
function random(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = state;
    value = Math.imul(value ^ (value >>> 15), value | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

/** Someone talking: bursts of sound of uneven strength, with pauses (the simulator's own). */
function talker(next) {
  let level = 0;
  let target = 0;
  let until = 0;
  return (now, dtMs) => {
    if (now >= until) {
      const pause = next() < 0.18;
      target = pause ? 0 : 0.35 + 0.65 * next();
      until = now + (pause ? 250 + 500 * next() : 90 + 170 * next());
    }
    level += (target - level) * (1 - Math.exp(-dtMs / (target > level ? 30 : 90)));
    return level;
  };
}

async function film(language) {
  const { instance } = await WebAssembly.instantiate(wasm, {});
  const engine = instance.exports;
  engine._initialize?.();
  const width = engine.sim_width();
  const height = engine.sim_height();
  const text = (pointer) => {
    const bytes = new Uint8Array(engine.memory.buffer, pointer);
    return new TextDecoder().decode(bytes.subarray(0, bytes.indexOf(0)));
  };
  const names = (table) =>
    Array.from({ length: engine.sim_count(table) }, (_, index) =>
      text(engine.sim_name(table, index))
    );
  const states = names(TABLE.states);
  const events = names(TABLE.events);
  const scenes = names(TABLE.scenes);
  const index = (list, name) => {
    const found = list.indexOf(name);
    if (found < 0) throw new Error(`the engine names no « ${name} »`);
    return found;
  };
  const codes = Array.from({ length: engine.sim_language_count() }, (_, i) =>
    text(engine.sim_language_code(i))
  );

  engine.sim_init(SEED, 0, 0);
  engine.sim_language(index(codes, language));

  const ffmpeg = spawn(
    'ffmpeg',
    [
      '-hide_banner', '-loglevel', 'error', '-y',
      '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', `${width}x${height}`, '-r', String(FPS), '-i', '-',
      // One thread, and no random identifier or date in the container: the same file every run.
      '-an', '-c:v', 'libvpx-vp9', '-crf', '36', '-b:v', '0', '-threads', '1', '-pix_fmt', 'yuv420p',
      '-fflags', '+bitexact', join(outDir, `companion-eyes.${language}.webm`),
      '-an', '-c:v', 'libx264', '-crf', '27', '-preset', 'slow', '-pix_fmt', 'yuv420p',
      '-movflags', '+faststart', join(outDir, `companion-eyes.${language}.mp4`),
    ],
    { stdio: ['pipe', 'inherit', 'inherit'] }
  );
  const closed = new Promise((resolve, reject) =>
    ffmpeg.on('close', (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg ${code}`))))
  );

  const five = Array.from({ length: 32 }, (_, v) => Math.round((v * 255) / 31));
  const six = Array.from({ length: 64 }, (_, v) => Math.round((v * 255) / 63));
  const frame = Buffer.alloc(width * height * 3);
  const next = random(SEED);
  const mic = talker(next);
  const voice = talker(next);
  const inputs = { mic: false, voice: false, gravity: [0, 1], spin: 0, finger: null };
  const seen = new Set();
  const posterScene = index(scenes, POSTER_SCENE);
  let poster = null;
  let posterIn = 0;
  let now = 0;
  let frames = 0;

  const write = (chunk) =>
    new Promise((resolve) => (ffmpeg.stdin.write(chunk) ? resolve() : ffmpeg.stdin.once('drain', resolve)));

  /** One frame: what is sensed, the engine's step, the panel as its brightness shows it. */
  async function step() {
    const dtMs = STEP_US / 1000;
    engine.sim_levels(inputs.mic ? mic(now, dtMs) : 0, inputs.voice ? voice(now, dtMs) : 0);
    engine.sim_gravity(inputs.gravity[0], inputs.gravity[1]);
    engine.sim_turning(0, inputs.spin);
    if (inputs.finger) engine.sim_finger(1, inputs.finger.x, inputs.finger.y);
    engine.sim_frame(STEP_US);
    for (const field of [STATUS.restScene, STATUS.reactionScene]) {
      const scene = engine.sim_status(field);
      if (scene >= 0) seen.add(scene);
    }
    const panel = new Uint16Array(engine.memory.buffer, engine.sim_panel(), width * height);
    const light = Math.min(1, engine.sim_light() / 1000);
    for (let i = 0, o = 0; i < panel.length; i++, o += 3) {
      const stored = panel[i];
      const pixel = ((stored & 0xff) << 8) | (stored >> 8);
      frame[o] = five[pixel >> 11] * light;
      frame[o + 1] = six[(pixel >> 5) & 63] * light;
      frame[o + 2] = five[pixel & 31] * light;
    }
    posterIn = engine.sim_status(STATUS.reactionScene) === posterScene ? posterIn + 1 : 0;
    if (!poster && posterIn === POSTER_DELAY_FRAMES) poster = Buffer.from(frame);
    await write(frame);
    now += dtMs;
    frames += 1;
  }

  const hold = async (seconds) => {
    for (let i = 0; i < Math.round(seconds * FPS); i++) await step();
  };
  const busy = () =>
    engine.sim_status(STATUS.reactionScene) >= 0 || engine.sim_status(STATUS.restScene) >= 0;
  /** As long as a scene plays, within bounds: a scene keeps its own pace. */
  const settle = async (least, most) => {
    await hold(least);
    for (let i = 0; i < Math.round((most - least) * FPS) && busy(); i++) await step();
  };
  const event = (name, x = width / 2, y = height / 2) => engine.sim_event(index(events, name), x, y);
  const state = (name) => engine.sim_state(index(states, name));
  const eye = { left: { x: width / 2 - 70, y: 212 }, right: { x: width / 2 + 70, y: 212 } };

  // Waking up: the panel lights up on a face that stretches.
  engine.sim_hour(9);
  engine.sim_bond(0.6);
  state('starting');
  await hold(1.5);
  state('idle');
  engine.sim_scene(index(scenes, 'wake_start'));
  await settle(2, 4);
  await hold(2);
  event('hello');
  await settle(2, 4);

  // A conversation: opened, heard, thought over, looked up, answered, closed.
  state('connecting');
  await hold(1.8);
  state('attentive');
  await hold(1.8);
  state('hearing');
  inputs.mic = true;
  await hold(3.5);
  inputs.mic = false;
  state('thinking');
  await hold(2.5);
  for (const lookup of ['reading', 'exploring', 'calculating', 'organizing', 'communicating', 'creating']) {
    state(`lookup_${lookup}`);
    await hold(2);
  }
  engine.sim_scene(index(scenes, 'lookup_done'));
  await hold(1.2);
  state('speaking');
  inputs.voice = true;
  await hold(4);
  inputs.voice = false;
  event('tap', eye.left.x, eye.left.y); // a finger cuts the voice short: « go on »
  await hold(1.2);
  state('ending');
  await hold(2);
  state('idle');
  await hold(2);

  // A finger: followed, then the eyes touched, stroked, tickled, flicked.
  inputs.finger = { x: 60, y: 140 };
  for (let i = 0; i <= 45; i++) {
    inputs.finger = { x: 60 + (250 * i) / 45, y: 140 + 160 * Math.sin((Math.PI * i) / 45) };
    await step();
  }
  inputs.finger = null;
  engine.sim_finger(0, 310, 140);
  await hold(1.5);
  event('tap', eye.left.x, eye.left.y);
  await settle(1.2, 2.5);
  event('tap', eye.right.x, eye.right.y);
  await settle(1.2, 2.5);
  event('tap', width / 2, eye.left.y);
  await settle(1.2, 2.5);
  event('double_tap', width / 2, 330);
  await settle(1.5, 3);
  inputs.finger = { x: width / 2, y: 330 };
  await hold(0.7);
  event('long_press', width / 2, 330);
  await hold(3.3);
  event('long_hold', width / 2, 330);
  await settle(2, 4);
  inputs.finger = null;
  engine.sim_finger(0, width / 2, 330);
  for (let i = 0; i < 3; i++) {
    event('stroke', width / 2, 330);
    await hold(0.9);
  }
  await settle(1, 3);
  event('tickle', width / 2, 330);
  await settle(1.5, 3);
  event('flick', width / 2, 330);
  await settle(1.5, 3);
  event('circle');
  await settle(1.5, 3.5);

  // The device itself: picked up, spun, shaken, dropped, turned, laid down.
  event('pickup');
  await settle(1.2, 2.5);
  event('spin');
  inputs.spin = 720;
  await hold(1.2);
  inputs.spin = 0;
  await settle(1, 3);
  event('shake');
  await hold(1.5);
  event('shake'); // shaken again: it plays dead
  await settle(2.5, 5);
  event('freefall');
  await hold(0.8);
  event('landed');
  await settle(2, 4.5);
  inputs.gravity = [0.96, 0.28]; // on its right side: the eyes fall to the low edge
  await hold(2.2);
  inputs.gravity = [-0.96, 0.28];
  await hold(2.2);
  inputs.gravity = [0, 1];
  await hold(1);
  inputs.gravity = [0.35, 0.94]; // tilted: two marbles
  await hold(1.2);
  inputs.gravity = [-0.35, 0.94];
  await hold(1.2);
  inputs.gravity = [0, 1];
  await hold(0.8);
  inputs.gravity = [0, -1];
  event('upside_down');
  await settle(2, 4);
  inputs.gravity = [0, 1];
  await hold(1);
  event('face_down');
  await hold(2.5);
  event('face_up');
  await settle(1.5, 3);
  event('button');
  await settle(1, 2.5);

  // Moods: content, sulky, weary; then the days it knows you.
  engine.sim_set_mood(MOOD.pleasure, 0.85);
  await hold(3);
  engine.sim_set_mood(MOOD.pleasure, -0.8);
  await hold(3.5);
  engine.sim_set_mood(MOOD.pleasure, 0);
  engine.sim_set_mood(MOOD.arousal, -0.85);
  await hold(3.5);
  engine.sim_set_mood(MOOD.arousal, 0);
  engine.sim_set_mood(MOOD.pleasure, 0.4);
  await hold(1);
  event('reunion');
  await settle(2.5, 5);
  event('surprise');
  await settle(2, 4.5);
  engine.sim_scene(index(scenes, 'huff'));
  await settle(2.5, 6);

  // Every scene not seen yet, each at its own pace and to its end (the longest takes 13 seconds).
  for (let scene = 0; scene < scenes.length; scene++) {
    if (seen.has(scene) || scenes[scene] === 'good_night') continue;
    engine.sim_scene(scene);
    await settle(1, 14);
    await hold(0.4);
  }

  // The night: a yawn, the eyes close; a touch wakes them a moment; morning.
  engine.sim_hour(23.2);
  engine.sim_scene(index(scenes, 'good_night'));
  await settle(3, 6);
  state('sleep');
  await hold(3);
  event('tap', width / 2, 330);
  await hold(4);
  engine.sim_hour(8);
  state('idle');
  engine.sim_scene(index(scenes, 'wake_up'));
  await settle(2.5, 5);
  await hold(2);

  ffmpeg.stdin.end();
  await closed;
  if (!poster) throw new Error(`the film never shows « ${POSTER_SCENE} » for its poster`);
  await new Promise((resolve, reject) => {
    const still = spawn(
      'ffmpeg',
      ['-hide_banner', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
        '-s', `${width}x${height}`, '-i', '-', '-frames:v', '1', '-c:v', 'libwebp',
        '-quality', '90', join(outDir, `companion-eyes.${language}.webp`)],
      { stdio: ['pipe', 'inherit', 'inherit'] }
    );
    still.on('close', (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg ${code}`))));
    still.stdin.end(poster);
  });
  const unseen = scenes.filter((name, scene) => !seen.has(scene));
  return { frames, seconds: frames / FPS, width, height, unseen };
}

mkdirSync(outDir, { recursive: true });
const record = {
  engine: createHash('sha256').update(wasm).digest('hex'),
  fps: FPS,
  seed: SEED,
  films: {},
};
/** The first characters of a file's SHA-256: the revision its address carries (`?v=`). */
const revision = (name) =>
  createHash('sha256').update(readFileSync(join(outDir, name))).digest('hex').slice(0, 12);

for (const language of languages) {
  const made = await film(language);
  record.films[language] = {
    seconds: Number(made.seconds.toFixed(2)),
    frames: made.frames,
    webm: revision(`companion-eyes.${language}.webm`),
    mp4: revision(`companion-eyes.${language}.mp4`),
    poster: revision(`companion-eyes.${language}.webp`),
  };
  record.width = made.width;
  record.height = made.height;
  console.log(`${language}: ${made.seconds.toFixed(1)} s, ${made.frames} frames` +
    (made.unseen.length ? `; never played: ${made.unseen.join(', ')}` : ''));
}
writeFileSync(join(outDir, 'companion-eyes.json'), `${JSON.stringify(record, null, 2)}\n`);
