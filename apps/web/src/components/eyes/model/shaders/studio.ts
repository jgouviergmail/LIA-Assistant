/**
 * The light every 3D companion and prop stands in, written as formulas: a sky, a warm
 * floor, one large soft box up on the viewer's right and what a glossy surface reflects of
 * them. Nothing is looked up in a picture, so a turning head keeps its light in the room.
 */
import { VIEWER } from '../framing';

/**
 * The camera, shared by every vertex: `uView` is the centre of the framing in model units,
 * then one over its half width and half height. The viewer stands where `framing.ts` says, and
 * the plane of the body (y = 0) is drawn at its true size. Five units are seen before it and
 * behind it: a companion may come right up to the glass.
 */
export const CAMERA = `
const float DISTANCE = ${VIEWER.far.toFixed(2)}, EYE_LEVEL = ${VIEWER.eye.toFixed(2)};
uniform vec4 uView;
vec4 seen(vec3 w) {
  float k = (DISTANCE + w.y) / DISTANCE;
  return vec4((w.x - uView.x * k) * uView.z, (w.z - EYE_LEVEL + (EYE_LEVEL - uView.y) * k) * uView.w, w.y * .2 * k, k);
}
vec3 towardsViewer(vec3 w) { return vec3(-w.x, -DISTANCE - w.y, EYE_LEVEL - w.z); }`;

export const STUDIO = `
const vec3 KEY = vec3(.5497, -.6197, .5597);
uniform vec2 uDaylight;

vec3 srgb(vec3 c) { return 1.055 * pow(max(c, 0.), vec3(.41667)) - .055; }

/* one soft box of light seen in a reflection */
float panel(vec3 r, vec3 dir, vec2 size, float soft) {
  float d = dot(r, dir);
  if (d <= .05) return 0.;
  vec3 side = normalize(cross(vec3(0., 0., 1.), dir)), up = cross(dir, side);
  vec2 q = abs(vec2(dot(r, side), dot(r, up)) / d) - size;
  return (1. - smoothstep(-soft, soft, q.x)) * (1. - smoothstep(-soft, soft, q.y));
}

/* what a matte point receives, from the share of the sky it sees */
vec3 daylight(vec3 n, float sky) {
  float wrap = max(dot(n, KEY) * .62 + .38, 0.);
  return mix(vec3(.46, .46, .50), vec3(.71, .715, .74), n.z * .5 + .5) * sky + vec3(.50, .485, .46) * wrap * wrap * mix(.55, 1., sky);
}

float keyBox(vec3 r) { return panel(r, normalize(vec3(.62, -.52, .59)), vec2(.42), .10) * 4.2; }

/* what a varnished point reflects of the room */
vec3 room(vec3 r) {
  float blur = panel(r, normalize(vec3(.62, -.52, .59)), vec2(.45), .75) * .45;
  float top = panel(r, normalize(vec3(0., .1, 1.)), vec2(.75, .42), .16) * 2.2;
  float warm = panel(r, normalize(vec3(-.79, -.52, .33)), vec2(.10, .22), .05) * 2.6;
  return vec3(keyBox(r) + blur + top) + vec3(1., .66, .42) * warm + mix(vec3(.05, .05, .07), vec3(.31, .36, .43), smoothstep(-.3, .9, r.z));
}

float fresnel(float facing) { return .04 + .96 * pow(1. - facing, 5.); }

/* the hour of the day leans on the finished colour, as it does on the 2D companions */
vec3 finished(vec3 c) {
  return srgb(min(c, 1.)) * vec3(1. + uDaylight.x * .025, 1. - uDaylight.y * .018, 1. + uDaylight.y * .035);
}`;
