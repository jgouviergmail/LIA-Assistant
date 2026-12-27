/** BIP's face: a drawing of light behind dark glass (`../faces.ts`). */
import { eachLash, LASH, LIGHT_LASHES } from '../lashes';

export const GLASS_FACE = `
uniform vec4 uFit;          /* the eyes: across, height, half width, half height */
uniform vec4 uFitMore;      /* height of the mouth, line of a closed eye, nothing, lashes */
uniform vec4 uMouth;        /* across, up, half width, sag */
uniform vec2 uStroke;       /* how the corners of the mouth part, half its thickness */
const vec3 CYAN = vec3(.262, .806, .972), LIGHT = vec3(.539, .905, .991);
const vec3 IRIS = vec3(.042, .162, .407), IRIS_LIT = vec3(.063, .301, .604);
float smoothMax(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return max(a, b) + h * h * h * k / 6.; }
float inside(float d, float s) { return 1. - smoothstep(-s, s, d); }

${LASH}
/* a look that travels fast stretches along its way and thins across it, at constant area */
vec2 travelling(vec2 p) {
  vec2 q = p - vec2(0., uFit.y), a = vec2(cos(uStretch.y), sin(uStretch.y)), b = vec2(-a.y, a.x);
  return vec2(0., uFit.y) + a * dot(q, a) / (1. + uStretch.x) + b * dot(q, b) * (1. + uStretch.x);
}

void eye(inout vec3 glass, inout float near, vec2 p, float side, vec4 lids, vec4 socket, vec4 brow, float shift, float s) {
  float EX = uFit.x, EZ = uFit.y, RX = uFit.z, RY = uFit.w, SHUT = uFitMore.y;
  vec2 o = vec2(p.x - side * EX, p.y - EZ) - socket.xy, q = o / socket.zw;
  float u = q.x * side, t2 = (u / RX) * (u / RX), size = min(socket.z, socket.w);
  float shut = -.28 * RY + .16 * RY * t2;
  float top = mix(1.16 * RY + lids.z * u * .6, shut, lids.x);
  float low = RY * (mix(-1.16, .56, lids.y) - .8 * lids.y * t2);
  low = mix(low, shut - SHUT, lids.x * lids.x);
  top = max(top, low + SHUT);
  float d = smoothMax((length(vec2(q.x / RX, q.y / RY)) - 1.) * .2, max(q.y - top, low - q.y), .045) * size;
  near = min(near, d);
  float shown = lookShown(lids);
  float turn = 1. - .1 * abs(uLook.x);
  vec2 gaze = vec2(uLook.x * .088, uLook.y * .060), i = q - gaze;
  float iris = (length(vec2(i.x / (turn * .159), i.y / .153)) - 1.) * .155;
  vec2 h = q - gaze * 1.07;
  float pupil = (length(vec2(h.x / (turn * .1095 * uLook.z), h.y / (.1156 * uLook.z))) - 1.) * .112;
  float glint = length(q - uGlint * vec2(.072, .049) + vec2(.048, -.0586) * uLook.z) - .0262;
  vec3 c = mix(CYAN, LIGHT, smoothstep(0., .034, -d));
  c = mix(c, mix(IRIS, IRIS_LIT, smoothstep(-.17, .17, -.62 * i.x - .55 * i.y)), inside(iris, s) * shown);
  c = mix(c, vec3(.0015, .0024, .0048), inside(pupil, s) * shown);
  c = mix(c, vec3(.86, .92, .95), inside(glint, s) * shown);
  glass = mix(glass, c, inside(d, s));
  if (uFitMore.w > .5) {
    float lash;
    ${eachLash(
      LIGHT_LASHES,
      '1.',
      distance => `lash = ${distance} * size;
    near = min(near, lash);
    glass = mix(glass, CYAN, inside(lash, s));`
    )}
  }
  float w = o.x * side - shift, a = clamp(w / brow.w, -1., 1.);
  float line = brow.x - brow.y * brow.w * a - brow.z * a * a;
  float stroke = length(vec2(w - brow.w * a, (o.y - line) * inversesqrt(1. + brow.y * brow.y))) - lids.w;
  near = min(near, stroke);
  glass = mix(glass, CYAN, inside(stroke, s));
}

void mouth(inout vec3 glass, inout float near, vec2 p, float s) {
  vec2 m = p - vec2(uMouth.x, uFitMore.x + uMouth.y);
  float half_ = uMouth.z, sag = uMouth.w, x = clamp(m.x, -half_, half_), at, slope;
  /* the nearest point of the curve: the stroke keeps its thickness however much it bends */
  for (int i = 0; i < 3; i++) {
    at = x / half_;
    slope = (2. * sag * at + uStroke.x) / half_;
    x = clamp(x + (m.x - x + (m.y - sag * (at * at - .35) - uStroke.x * at) * slope) / (1. + slope * slope), -half_, half_);
  }
  at = x / half_;
  float stroke = length(m - vec2(x, sag * (at * at - .35) + uStroke.x * at)) - uStroke.y;
  near = min(near, stroke);
  glass = mix(glass, CYAN, inside(stroke, s));
}

vec3 glass(vec2 p) {
  float s = max(uPixel * .75, .0016), near = 9.;
  vec3 c = vec3(.0024, .0048, .0130);
  vec2 q = travelling(p);
  eye(c, near, q, -1., uEyes[0], uSockets[0], uBrows[0], uBrowShift.x, s);
  eye(c, near, q, 1., uEyes[1], uSockets[1], uBrows[1], uBrowShift.y, s);
  mouth(c, near, p, s);
  float away = max(near, 0.);
  float halo = (exp(-away / .015) * .24 + exp(-away / .055) * .045) * uLook.w * smoothstep(-.002, .002, near);
  return c + vec3(.007, .216, .578) * halo;
}
`;
