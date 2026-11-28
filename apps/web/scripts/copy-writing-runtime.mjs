#!/usr/bin/env node
/** Self-host the pinned, unmodified Word workers, fonts and required licence notices. */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const web = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const target = join(web, 'public', 'word');
const engine = dirname(require.resolve('@superdoc/docx-engine/package.json'));
const fonts = dirname(require.resolve('@superdoc/fonts/package.json'));
const superdoc = dirname(dirname(require.resolve('superdoc')));
const version = JSON.parse(readFileSync(join(engine, 'package.json'), 'utf8')).version;
const manifest = JSON.parse(readFileSync(join(engine, 'dist-cdn', 'manifest.json'), 'utf8'));
const hash = value => createHash('sha256').update(value).digest('hex');

function fenced(root, name) {
  const path = resolve(root, name);
  const suffix = relative(root, path);
  if (
    isAbsolute(suffix) ||
    suffix === '..' ||
    suffix.startsWith(`..${process.platform === 'win32' ? '\\' : '/'}`)
  ) {
    throw new Error('Word runtime path escaped its declared root');
  }
  return path;
}

function copied(path, value) {
  if (existsSync(path) && hash(readFileSync(path)) === hash(value)) return;
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, value);
}

for (const item of manifest.files) {
  const value = readFileSync(fenced(join(engine, 'dist-cdn'), item.path));
  if (value.length !== item.sizeBytes || hash(value) !== item.sha256) {
    throw new Error('The installed Word worker differs from its vendor manifest');
  }
  copied(fenced(join(target, version), item.path), value);
}
copied(
  join(target, version, 'manifest.json'),
  readFileSync(join(engine, 'dist-cdn', 'manifest.json'))
);
for (const entry of [manifest.domWorkerRelativePath, manifest.moduleRelativePath]) {
  if (!manifest.files.some(item => item.path === entry)) {
    throw new Error('A Word runtime entry is absent from its integrity manifest');
  }
}
copied(
  join(target, 'document-worker.mjs'),
  Buffer.from(`import ${JSON.stringify(`./${version}/${manifest.domWorkerRelativePath}`)};\n`)
);
copied(
  join(target, 'engine.mjs'),
  Buffer.from(`export * from ${JSON.stringify(`./${version}/${manifest.moduleRelativePath}`)};\n`)
);

function tree(source, destination) {
  for (const entry of readdirSync(source, { withFileTypes: true })) {
    if (entry.isSymbolicLink()) throw new Error('Unexpected link in the Word runtime');
    if (entry.isDirectory()) tree(join(source, entry.name), join(destination, entry.name));
    else copied(join(destination, entry.name), readFileSync(join(source, entry.name)));
  }
}
tree(join(fonts, 'assets'), join(target, 'fonts'));
for (const name of ['LICENSE', 'NOTICE']) {
  copied(join(target, 'notices', 'superdoc', name), readFileSync(join(superdoc, name)));
}
