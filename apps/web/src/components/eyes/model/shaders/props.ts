/** Everything around a 3D companion: one small program, a kind of matter per material. */
import { CAMERA, STUDIO } from './studio';

/** Width of one stitch, as the scarf was counted (`scripts/assets/props/weather.py`). */
const STITCH = 0.034;

export const propsVertex = (materials: number) => `
precision highp float;
attribute vec3 aPosition, aNormal;
attribute vec2 aBoneMaterial, aCoordinates;
attribute float aSky;
uniform vec4 uPlace[3];
uniform float uScale, uCoordinates;
uniform vec4 uColours[${materials}], uTurned[${materials}];
varying vec3 vNormal, vViewer, vColour, vTurned;
varying vec2 vAt;
varying float vSky, vKind, vGloss;
${CAMERA}
void main() {
  vec4 p = vec4(aPosition * uScale, 1.);
  vec3 w = vec3(dot(uPlace[0], p), dot(uPlace[1], p), dot(uPlace[2], p));
  int m = int(aBoneMaterial.y + .5);
  vec4 colour = uColours[m], turned = uTurned[m];
  vNormal = vec3(dot(uPlace[0].xyz, aNormal), dot(uPlace[1].xyz, aNormal), dot(uPlace[2].xyz, aNormal));
  vViewer = towardsViewer(w);
  vColour = colour.rgb;
  vTurned = turned.rgb;
  vKind = colour.a;
  vGloss = turned.a;
  vAt = aCoordinates * uCoordinates;
  vSky = aSky;
  gl_Position = seen(w);
}`;

export const PROPS_FRAGMENT = `
precision highp float;
varying vec3 vNormal, vViewer, vColour, vTurned;
varying vec2 vAt;
varying float vSky, vKind, vGloss;
uniform float uPixel;
uniform vec4 uTint;    /* colour it is seen through, and how solid it is */
uniform vec4 uBeat;    /* what its own motion says: the light it gives, the window of a gust, the wisps of a mist */
${STUDIO}

/* Chevrons of a stocking stitch: two leaning strands a column, a groove between columns. */
vec3 knitted(vec2 at, vec3 lit, vec3 deep) {
  float seenAt = ${STITCH} / uPixel;
  float across = abs(fract(at.y) - .5) * 2.;
  float along = fract(at.x + across * .55);
  float strand = sin(3.1416 * across) * .55 + .45;
  float loop_ = sin(3.1416 * along);
  float height = strand * (.35 + .65 * loop_);
  return mix(deep, lit, mix(.72, height * 1.08, clamp(seenAt / 4. - .25, 0., 1.)));
}

float scattered(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float rolling(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(scattered(i), scattered(i + vec2(1., 0.)), f.x), mix(scattered(i + vec2(0., 1.)), scattered(i + 1.), f.x), f.y);
}

void main() {
  vec3 v = normalize(vViewer), n = normalize(vNormal);
  if (dot(n, v) < 0.) n = -n;
  vec3 r = reflect(-v, n);
  float facing = max(dot(n, v), 0.), rim = 1. - facing, f = fresnel(facing);
  vec3 colour = vColour * uTint.rgb, turned = vTurned * uTint.rgb, c;
  float solid = uTint.a;
  if (vKind < .5) {                                   /* paint */
    c = mix(turned, colour, .35 + .65 * vSky) * daylight(n, vSky) + room(r) * f * vGloss * mix(.45, 1., vSky);
  } else if (vKind < 1.5) {                           /* wool */
    c = knitted(vAt, colour, turned) * daylight(n, vSky) * 1.06 + colour * rim * rim * rim * .30;
  } else if (vKind < 2.5) {                           /* ice */
    float facet = dot(n, KEY) * .5 + .5;
    c = mix(turned, colour, clamp(.12 + .62 * facet + .42 * vAt.y * vAt.y, 0., 1.)) * (.48 + .62 * facet) * mix(.62, 1., vSky);
    c += vec3(.55, .86, 1.) * rim * rim * .42 + room(r) * (f + .06) * vGloss;
  } else if (vKind < 3.5) {                           /* water */
    float through = max(dot(-n, KEY), 0.);
    c = mix(turned, colour, rim * rim * .75 + through * through * .55) + vec3(1.) * smoothstep(.90, .97, dot(r, KEY)) * .9 + room(r) * f;
    solid *= .90;
  } else if (vKind < 4.5) {                           /* cloud */
    float lit = dot(n, KEY) * .5 + .5;
    c = mix(turned, colour, smoothstep(.10, .78, lit * (.35 + .65 * vSky) + .10 * n.z)) + colour * rim * rim * .10;
    c += uBeat.rgb;
  } else if (vKind < 5.5) {                           /* its own light */
    c = mix(turned, colour, pow(facing, .8)) * (.80 + .34 * dot(n, KEY)) * (1. + uBeat.x) + keyBox(r) * .10 * vGloss;
  } else if (vKind < 6.5) {                           /* mist */
    float away = length(vAt * 2. - 1.);
    float soft = 1. - smoothstep(0., 1., away);
    c = colour;
    soft *= soft * (3. - 2. * soft);
    vec2 w = vAt * vec2(3.2, 2.1) + uBeat.xy;
    float wisps = rolling(w) * .62 + rolling(w * 2.3 + 7.) * .38;
    solid *= soft * mix(1., smoothstep(.12, .78, wisps + soft * .28), uBeat.z);
  } else if (vKind < 7.5) {                           /* a line of wind */
    c = colour;
    solid *= smoothstep(uBeat.x, uBeat.x + uBeat.z, vAt.x) * (1. - smoothstep(uBeat.y - uBeat.z, uBeat.y, vAt.x));
  } else {                                            /* thin */
    float through = max(dot(-n, KEY), 0.);
    c = mix(turned, colour, .30 + .70 * vSky) * (daylight(n, vSky) + through * .38) + room(r) * f * vGloss * vSky;
  }
  if (solid < .004) discard;
  vec3 done = vKind > 5.5 && vKind < 7.5 ? srgb(c) : finished(c);
  gl_FragColor = vec4(done * solid, solid);
}`;
