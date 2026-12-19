import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { tmpdir } from 'node:os';

import * as xcode from '../xcode-sources.mjs';
import * as gradle from '../android-gradle.mjs';

function fixture(t) {
  const directory = mkdtempSync(join(tmpdir(), 'lia-native-build-'));
  t.after(() => {
    assert.equal(dirname(resolve(directory)), resolve(tmpdir()));
    assert.ok(directory.startsWith(join(tmpdir(), 'lia-native-build-')));
    rmSync(directory, { recursive: true, force: true });
  });
  return directory;
}

function write(path, content) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content);
  return path;
}

const targetId = '1234567890ABCDEF12345678';
const projectText = (id = targetId) => `/* Begin PBXNativeTarget section */
\t\t${id} /* App */ = {
\t\t\tisa = PBXNativeTarget;
\t\t\tname = App;
\t\t\tproductReference = ABCDEF1234567890ABCDEF12 /* App.app */;
\t\t\tproductType = "com.apple.product-type.application";
\t\t};
/* End PBXNativeTarget section */
`.replaceAll('\\t', '\t');

function iosFixture(t, swift = 'import UIKit\n') {
  const directory = fixture(t);
  const project = write(join(directory, 'App.xcodeproj/project.pbxproj'), projectText());
  write(join(directory, 'App/Main.swift'), swift);
  return { directory, project };
}

test('shared App scheme derives the target UUID and is idempotent', t => {
  const { project } = iosFixture(t);
  const first = xcode.ensureSharedAppScheme(project);
  const content = readFileSync(first.path, 'utf8');
  assert.match(content, new RegExp(`BlueprintIdentifier="${targetId}"`));
  assert.match(content, /parallelizeBuildables="YES"/);
  assert.match(content, /buildImplicitDependencies="YES"/);
  assert.match(content, /BuildableName="App.app"/);
  assert.match(content, /LaunchAction buildConfiguration="Debug"/);
  assert.match(content, /BuildableProductRunnable runnableDebuggingMode="0"/);
  assert.match(content, /ArchiveAction buildConfiguration="Release"/);
  assert.equal(first.created, true);
  assert.equal(xcode.ensureSharedAppScheme(project).created, false);
  assert.equal(readFileSync(first.path, 'utf8'), content);
});

test('shared scheme never overwrites an unexpected existing file', t => {
  const { project } = iosFixture(t);
  const scheme = write(join(dirname(project), 'xcshareddata/xcschemes/App.xcscheme'), '<Scheme owner="user"/>');
  assert.throws(() => xcode.ensureSharedAppScheme(project), /existing|collision/i);
  assert.equal(readFileSync(scheme, 'utf8'), '<Scheme owner="user"/>');
});

for (const shape of ['missing', 'duplicate']) {
  test(`shared scheme rejects ${shape} App targets`, t => {
    const { project } = iosFixture(t);
    writeFileSync(project, shape === 'missing' ? 'no target here' : projectText() + projectText('ABCDEF1234567890ABCDEF12'));
    assert.throws(() => xcode.ensureSharedAppScheme(project), /App target|ambiguous/i);
  });
}

// The shapes Capacitor 9.2.0 generates with no Cordova plugin: settings that
// include no Cordova module, a Cordova directory `cap add` still extracts but
// nothing wires (flatDir included), the Firebase block preparation declares,
// and its own capacitor.build.gradle.
function androidFixture(t) {
  const directory = fixture(t);
  write(join(directory, 'package.json'), JSON.stringify({ dependencies: {} }));
  const android = join(directory, 'android');
  const app = write(join(android, 'app/build.gradle'), `dependencies {
    // lia-shell: managed dependencies
    implementation platform('com.google.firebase:firebase-bom:35.3.0')
    implementation 'com.google.firebase:firebase-messaging'
    implementation fileTree(include: ['*.jar'], dir: 'libs')
    implementation project(':capacitor-android')
}
`);
  const capacitor = write(join(android, 'app/capacitor.build.gradle'), `android {
  compileOptions {
      sourceCompatibility JavaVersion.VERSION_21
      targetCompatibility JavaVersion.VERSION_21
  }
}

dependencies {

}
`);
  write(join(android, 'build.gradle'), `buildscript {
    repositories {
        google()
        mavenCentral()
    }
}
`);
  const settings = write(join(android, 'settings.gradle'), `include ':app'

apply from: 'capacitor.settings.gradle'
`);
  write(join(android, 'capacitor.settings.gradle'), `include ':capacitor-android'
project(':capacitor-android').projectDir = new File('../node_modules/@capacitor/android/capacitor')
`);
  write(join(android, 'capacitor-cordova-android-plugins/build.gradle'), `repositories {
    flatDir{
        dirs 'src/main/libs', 'libs'
    }
}
`);
  return { directory, android, app, capacitor, settings };
}

test('a Capacitor 9 project with no local repository passes, and nothing is written', t => {
  const { android, app, capacitor } = androidFixture(t);
  const originals = [readFileSync(app, 'utf8'), readFileSync(capacitor, 'utf8')];
  assert.equal(gradle.refuseLocalRepositories(android).checked.length, 3);
  assert.deepEqual([readFileSync(app, 'utf8'), readFileSync(capacitor, 'utf8')], originals);
});

test('a .gitkeep in the app libs is no artifact', t => {
  const { android } = androidFixture(t);
  write(join(android, 'app/libs/.gitkeep'), '');
  assert.equal(gradle.refuseLocalRepositories(android).checked.length, 3);
});

for (const file of ['app/build.gradle', 'app/capacitor.build.gradle', 'build.gradle']) {
  test(`a flatDir repository coming back is refused, never removed: ${file}`, t => {
    const { android } = androidFixture(t);
    const target = join(android, file);
    const changed = `repositories {\n    flatDir{\n        dirs 'libs'\n    }\n}\n${readFileSync(target, 'utf8')}`;
    writeFileSync(target, changed);
    assert.throws(() => gradle.refuseLocalRepositories(android), /flatDir/);
    assert.equal(readFileSync(target, 'utf8'), changed);
  });
}

for (const settingsFile of ['settings.gradle', 'capacitor.settings.gradle']) {
  test(`a Cordova plugins module wired into the build is refused: ${settingsFile}`, t => {
    const { android } = androidFixture(t);
    const target = join(android, settingsFile);
    writeFileSync(
      target,
      `${readFileSync(target, 'utf8')}include ':capacitor-cordova-android-plugins'\n` +
        "project(':capacitor-cordova-android-plugins').projectDir = new File('./capacitor-cordova-android-plugins/')\n"
    );
    assert.throws(() => gradle.refuseLocalRepositories(android), /Cordova plugins module is wired/);
  });
}

for (const artifact of ['app/libs/custom.aar', 'app/libs/custom.jar', 'app/libs/nested/custom.AAR']) {
  test(`a local artifact is refused: ${artifact}`, t => {
    const { android } = androidFixture(t);
    write(join(android, artifact), 'user library');
    assert.throws(() => gradle.refuseLocalRepositories(android), /local artifact/i);
  });
}

test('a declared Cordova package is refused', t => {
  const { directory, android } = androidFixture(t);
  write(join(directory, 'package.json'), JSON.stringify({ dependencies: { 'cordova-example': '1.0.0' } }));
  write(join(directory, 'node_modules/cordova-example/package.json'), JSON.stringify({ cordova: { id: 'cordova-example' } }));
  assert.throws(() => gradle.refuseLocalRepositories(android), /Cordova plugin/i);
});

test('simulator arguments preserve unsigned builds and keep metadata opt-out out of project files', async t => {
  const { project } = iosFixture(t);
  const before = readFileSync(project, 'utf8');
  const { iosSimulatorBuildArguments } = await import('../build.mjs');
  const args = iosSimulatorBuildArguments(dirname(project));
  assert.ok(args.includes('-scheme') && args.includes('App'));
  assert.ok(args.includes('generic/platform=iOS Simulator'));
  for (const setting of ['ONLY_ACTIVE_ARCH=NO', 'CODE_SIGNING_ALLOWED=NO', 'CODE_SIGNING_REQUIRED=NO', 'LM_SKIP_METADATA_EXTRACTION=YES']) assert.ok(args.includes(setting), setting);
  assert.ok(!args.includes('-target'));
  assert.equal(readFileSync(project, 'utf8'), before);
});

test('an AppIntents source refuses the simulator metadata opt-out', async t => {
  const { project } = iosFixture(t, 'import AppIntents\n');
  const { iosSimulatorBuildArguments } = await import('../build.mjs');
  assert.throws(() => iosSimulatorBuildArguments(dirname(project)), /AppIntents|metadata/i);
});

test('Cordova plugin.xml is refused even without package metadata', t => {
  const { directory, android } = androidFixture(t);
  write(join(directory, 'package.json'), JSON.stringify({ dependencies: { 'cordova-example': '1.0.0' } }));
  write(join(directory, 'node_modules/cordova-example/package.json'), '{}');
  write(join(directory, 'node_modules/cordova-example/plugin.xml'), '<plugin id="cordova-example"/>');
  assert.throws(() => gradle.refuseLocalRepositories(android), /Cordova plugin/i);
});

test('Android-specific includePlugins is checked', t => {
  const { directory, android } = androidFixture(t);
  write(join(directory, 'capacitor.config.json'), JSON.stringify({ android: { includePlugins: ['cordova-example'] } }));
  write(join(directory, 'node_modules/cordova-example/package.json'), '{}');
  write(join(directory, 'node_modules/cordova-example/plugin.xml'), '<plugin id="cordova-example"/>');
  assert.throws(() => gradle.refuseLocalRepositories(android), /Cordova plugin/i);
});

test('a local artifact added after preparation is still refused', t => {
  const { android } = androidFixture(t);
  gradle.refuseLocalRepositories(android);
  write(join(android, 'app/libs/added-later.aar'), 'user library');
  assert.throws(() => gradle.refuseLocalRepositories(android), /local artifact/i);
});
