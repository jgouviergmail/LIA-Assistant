/**
 * Declare the shell's own Gradle dependencies in the generated Android project.
 *
 * Firebase Cloud Messaging is the only route to an Android device, and it is
 * not something Capacitor generates. Two ways to add it: shadow the whole
 * generated `app/build.gradle` in `native/`, or transform it. Transforming
 * wins for the same reason `xcode-sources.mjs` transforms the pbxproj — a
 * shadowed file freezes whatever Capacitor shipped the day it was copied, and
 * every upgrade then silently reverts its own changes.
 *
 * Note what is deliberately NOT added: the `com.google.gms.google-services`
 * plugin. It exists to bake ONE Firebase project into the binary, and this app
 * is published once for servers that each own a different one. Capacitor's
 * generated build file already applies that plugin only when a
 * `google-services.json` is present, so leaving the file out is the supported
 * path rather than a workaround.
 */

import { lstatSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

/**
 * The Firebase Android BoM, which then versions the individual artifacts.
 *
 * Pinned exactly: an unpinned platform declaration makes the build's output
 * depend on the day it ran, which is the class of thing this repository's
 * release contract forbids outright.
 */
const FIREBASE_BOM = 'com.google.firebase:firebase-bom:35.3.0';

const DEPENDENCIES = [
  `implementation platform('${FIREBASE_BOM}')`,
  "implementation 'com.google.firebase:firebase-messaging'",
];

/** Marks our block so a re-run recognises its own work. */
const MARKER = '// lia-shell: managed dependencies';

/**
 * Add the shell's dependencies to a generated `app/build.gradle`, idempotently.
 *
 * @param {string} gradlePath Absolute path to the generated file.
 * @returns {{added: string[], skipped: string[]}} What the run did.
 */
export function declareGradleDependencies(gradlePath) {
  const original = readFileSync(gradlePath, 'utf8');

  if (original.includes(MARKER)) {
    return { added: [], skipped: DEPENDENCIES };
  }

  // Anchor on the LAST `dependencies {` opening: Capacitor's file has a single
  // one, but anchoring on the last occurrence survives a future template that
  // grows a `buildscript { dependencies { ... } }` above it — where our
  // artifacts would be a build-time classpath entry rather than an app
  // dependency, and would fail in a way that reads like a Firebase problem.
  const opening = original.lastIndexOf('\ndependencies {');
  if (opening === -1) {
    throw new Error(`no dependencies block found in ${gradlePath}`);
  }

  const insertAt = opening + '\ndependencies {'.length;
  const block = [
    '',
    `    ${MARKER}`,
    ...DEPENDENCIES.map((line) => `    ${line}`),
  ].join('\n');

  writeFileSync(gradlePath, original.slice(0, insertAt) + block + original.slice(insertAt), 'utf8');
  return { added: DEPENDENCIES, skipped: [] };
}

/** Reject local inputs whose resolution might need a flat directory repository. */
function assertNoLocalArtifacts(directory) {
  let stat;
  try { stat = lstatSync(directory); } catch (error) {
    if (error && error.code === 'ENOENT') return;
    throw error;
  }
  if (stat.isSymbolicLink() || !stat.isDirectory()) {
    throw new Error(`unexpected local artifact path at ${directory}`);
  }
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) assertNoLocalArtifacts(path);
    else if (entry.name !== '.gitkeep' || entry.isSymbolicLink()) {
      throw new Error(`local artifact at ${path}; review its repository before preparing`);
    }
  }
}

/** Read an optional native input without masking invalid/unreadable files. */
function readOptionalNativeFile(path) {
  try { return readFileSync(path, 'utf8'); }
  catch (error) {
    if (error && error.code === 'ENOENT') return undefined;
    throw error;
  }
}

/** Capacitor also discovers a Cordova plugin by its plugin.xml, without JSON metadata. */
function assertNoCordovaPlugins(packageRoot) {
  const manifest = JSON.parse(readFileSync(join(packageRoot, 'package.json'), 'utf8'));
  const packages = new Set(Object.keys({ ...manifest.dependencies, ...manifest.devDependencies, ...manifest.optionalDependencies }));
  const rawConfig = readOptionalNativeFile(join(packageRoot, 'capacitor.config.json'));
  const config = rawConfig === undefined ? {} : JSON.parse(rawConfig);
  for (const included of [config.includePlugins, config.android?.includePlugins]) {
    if (included === undefined) continue;
    if (!Array.isArray(included)) throw new Error('unexpected includePlugins configuration');
    for (const name of included) packages.add(name);
  }
  for (const name of packages) {
    if (typeof name !== 'string' || !/^(?:@[a-z0-9._-]+\/)?[a-z0-9._-]+$/.test(name)) {
      throw new Error('unexpected native dependency name');
    }
    const directory = join(packageRoot, 'node_modules', name);
    const descriptor = JSON.parse(readFileSync(join(directory, 'package.json'), 'utf8'));
    if (Object.hasOwn(descriptor, 'cordova') || readOptionalNativeFile(join(directory, 'plugin.xml')) !== undefined) {
      throw new Error(`Cordova plugin ${name} requires repository review before preparing`);
    }
  }
}

/**
 * Hold the generated project to having no local repository, and change nothing.
 *
 * Capacitor 8 wired two `flatDir` repositories nothing here used (the app
 * module's and the Cordova plugins module's), and preparation removed them.
 * Capacitor 9 wires neither while no Cordova plugin exists: `cap add` still
 * extracts a `capacitor-cordova-android-plugins` directory, flatDir included,
 * but no settings file includes it, so Gradle never evaluates it (measured on
 * 9.2.0). What is held here is therefore what the build READS: the Cordova
 * module stays out of the settings, and no Gradle file the build evaluates
 * declares a `flatDir` — one coming back is a template change to review, never
 * a block to delete in silence. Local JAR/AAR artifacts stay refused: the app
 * module's `fileTree(include: ['*.jar'], dir: 'libs')` compiles any jar
 * dropped there.
 *
 * @param {string} androidRoot Generated Android directory.
 * @returns {{checked: string[]}} The Gradle files read.
 */
export function refuseLocalRepositories(androidRoot) {
  assertNoCordovaPlugins(dirname(androidRoot));
  assertNoLocalArtifacts(join(androidRoot, 'app', 'libs'));
  for (const settings of [join(androidRoot, 'settings.gradle'), join(androidRoot, 'capacitor.settings.gradle')]) {
    const text = readOptionalNativeFile(settings);
    if (text !== undefined && text.includes('capacitor-cordova-android-plugins')) {
      throw new Error(`the Cordova plugins module is wired into the build by ${settings}; review the generated template`);
    }
  }
  const checked = [
    join(androidRoot, 'build.gradle'),
    join(androidRoot, 'app', 'build.gradle'),
    join(androidRoot, 'app', 'capacitor.build.gradle'),
  ];
  for (const file of checked) {
    const text = readOptionalNativeFile(file);
    if (text !== undefined && /\bflatDir\s*\{/.test(text)) {
      throw new Error(`unexpected flatDir repository in ${file}; review the generated template`);
    }
  }
  return { checked };
}
