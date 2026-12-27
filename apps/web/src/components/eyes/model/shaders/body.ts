/**
 * A 3D companion's body: rigid parts carried by bones, each of its own matter, and a living
 * face drawn on one of them. The program is put together for one body: it only carries the
 * kinds of matter, and the one kind of face, that this body shows.
 */
import { BODY_KINDS, type BodyKind } from '../body-paints';
import { GLASS_FACE } from './glass-face';
import { MATTER, MATTER_BASE } from './matter';
import { panelFace } from './panel-face';
import { SKIN_FACE } from './skin-face';
import { CAMERA, STUDIO } from './studio';

/** What the face is drawn on: BIP's dark glass, a skin, or the bright panel of the screen,
 * whose eyes are solid shapes or strokes. */
export type FaceKind = 'glass' | 'skin' | 'panel' | 'strokes';

/** A tube of light needs to know which way it runs: its file says it in place of coordinates. */
const TUBE = { declared: 'varying vec3 vAlong;\n' } as const;

export const bodyVertex = (bones: number, materials: number, tube: boolean) => `
precision highp float;
attribute vec3 aPosition, aNormal;
attribute vec2 aBoneMaterial;
attribute float aSky;
attribute vec4 aMore;
uniform vec4 uBones[${bones * 3}];
uniform vec4 uColours[${materials}], uDeeps[${materials}], uEdges[${materials}];
uniform float uScale, uFaceOn;
varying vec3 vNormal, vViewer, vRest, vColour, vDeep, vEdge;
varying vec4 vMore;
varying vec4 vKind;   /* kind, gloss, sheen, whether the face is drawn here */
varying float vSky;
${tube ? TUBE.declared : ''}${CAMERA}
void main() {
  int b = int(aBoneMaterial.x + .5) * 3, m = int(aBoneMaterial.y + .5);
  vec4 p = vec4(aPosition * uScale, 1.);
  vec3 w = vec3(dot(uBones[b], p), dot(uBones[b + 1], p), dot(uBones[b + 2], p));
  vNormal = vec3(dot(uBones[b].xyz, aNormal), dot(uBones[b + 1].xyz, aNormal), dot(uBones[b + 2].xyz, aNormal));
  vViewer = towardsViewer(w);
  vRest = p.xyz;
  vColour = uColours[m].rgb;
  vDeep = uDeeps[m].rgb;
  vEdge = uEdges[m].rgb;
  vKind = vec4(uColours[m].a, uDeeps[m].a, uEdges[m].a, abs(aBoneMaterial.y - uFaceOn) < .5 ? 1. : 0.);
  vMore = aMore;
${
  tube
    ? `  vec3 along = aMore.xyz * 2. - 1.;
  vAlong = vec3(dot(uBones[b].xyz, along), dot(uBones[b + 1].xyz, along), dot(uBones[b + 2].xyz, along));
`
    : ''
}  vSky = aSky;
  gl_Position = seen(w);
}`;

/** What only a sculpted face reads, and the one rule of what its lids leave of its look. */
const SCULPTED = `uniform vec2 uGlint;        /* where the catch-lights are */
uniform vec2 uStretch;      /* how much the pair stretches, and which way */
/* A cheek never closes an eye by itself: however high it rises, the look stays whole, never a
   ghost nor a blank (owner, 2026-12-20). A lid almost down takes the look away: a closed eye is a
   line, not a slit of pupil. */
float lookShown(vec4 lids) {
  return 1. - smoothstep(.74, .92, lids.x);
}
`;
const FACES: Readonly<Record<FaceKind, string>> = {
  glass: SCULPTED + GLASS_FACE,
  skin: SCULPTED + SKIN_FACE,
  panel: panelFace('solid'),
  strokes: panelFace('stroke'),
};

/** One line of the choice between kinds. */
const branch = (kind: BodyKind) =>
  `if (vKind.x > ${BODY_KINDS[kind] - 0.5} && vKind.x < ${BODY_KINDS[kind] + 0.5}) `;

export function bodyFragment(kinds: readonly BodyKind[], face: FaceKind): string {
  const plain = (Object.keys(MATTER) as (keyof typeof MATTER)[]).filter(k => kinds.includes(k));
  const choose = plain.map(kind => `  ${branch(kind)}c = ${kind}(s);`).join('\n');
  // A brow thrown up climbs over the frame of the screen: it is drawn on whatever stands there.
  const panel = `  ${branch('panel')}c = panel(s.rest.xz) + vec3(keyBox(s.r) * .022 + s.f * .10);
  else if (s.n.y < -.15 && s.rest.z > uFit.x) brows(c, s.rest.xz, max(uPixel * .75, .0014));`;
  const own = {
    glass: `  ${branch('glass')}c = glass(s.rest.xz) + vec3(keyBox(s.r) * .030 + s.f * .10);`,
    skin: `  if (vKind.w > .5 && s.rest.y < 0.) livingFace(c, s.rest.xz, s.sky);`,
    panel,
    strokes: panel,
  }[face];
  return `
precision highp float;
varying vec3 vNormal, vViewer, vRest, vColour, vDeep, vEdge;
varying vec4 vMore, vKind;
varying float vSky;
${kinds.includes('neon') ? TUBE.declared : ''}uniform float uPixel;       /* size of one drawn pixel, in model units */
uniform vec4 uEyes[2];      /* upper lid, lower lid, slope, thickness of the brow */
uniform vec4 uSockets[2];   /* travel across and up, then width and height */
uniform vec4 uBrows[2];     /* height, slope, bend, half length */
uniform vec2 uBrowShift;
uniform vec4 uLook;         /* gaze across and up, pupil, halo */
${STUDIO}
${MATTER_BASE}
${plain.map(kind => MATTER[kind].trim()).join('\n')}
${FACES[face]}
void main() {
  Surface s;
  s.n = normalize(vNormal);
  s.v = normalize(vViewer);
  s.r = reflect(-s.v, s.n);
  s.facing = max(dot(s.n, s.v), 0.);
  s.f = fresnel(s.facing);
  s.colour = vColour; s.deep = vDeep; s.edge = vEdge;
  s.gloss = vKind.y; s.sheen = vKind.z;
  s.sky = vSky; s.at = vMore.xy; s.tint = vMore.z; s.worn = vMore.w;
  s.rest = vRest;
  vec3 c = vec3(0.);
${choose}
${own}
  gl_FragColor = vec4(finished(c), 1.);
}`;
}
