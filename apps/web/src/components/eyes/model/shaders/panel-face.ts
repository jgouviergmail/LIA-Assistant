/**
 * The face of the screen: one of six drawings, in ink, on a bright panel. The drawings are the
 * page's own (`styles/eyes.css`), read by `../panel.ts`; a style is drawn either as a solid
 * shape under its lids, or with a stroke.
 */

/** How the eyes of a screen are drawn. */
export type PanelDrawing = 'solid' | 'stroke';

const SOLID_EYE = `
float drawnEye(inout vec3 c, vec2 p, int one, vec4 at, vec4 pose, vec4 round_, vec4 lids, float anchor, float s) {
  vec2 q = turned(p - at.xy, -pose.x);
  float close_ = max(lids.w, 0.), seat = -.05 * 2. * at.w;
  q.y = (q.y - seat) / (1. - lids.w * .1) + seat;
  /* a lid covers an intact eye: the blink, then the sustained one */
  float d = -9.;
  if (close_ > .001) {
    vec2 span = vec2(at.z * 1.15, at.w * (1. - .86 * close_));
    d = cornered(q - vec2(0., -.06 * close_ * at.w), span, vec2(min(close_ * .5 * uEm, min(span.x, span.y)))).x;
  }
  vec2 b = turned((q - vec2(0., anchor)) / pose.zw, -pose.y) + vec2(0., anchor);
  vec2 r = b.y > 0. ? round_.xy : round_.zw;
  vec3 shape = cornered(b, at.zw, max(r, vec2(.0001)));
  d = max(d, shape.x * pulled(shape.yz, pose));
  if (lids.x + lids.y > .0005) {
    vec2 span = vec2(at.z * 1.02, max(at.w - .5 * (lids.x + lids.y), .004));
    vec3 cover = cornered(b - vec2(0., .5 * (lids.y - lids.x)), span, vec2(max(min(lids.z, min(span.x, span.y)), .0001)));
    d = max(d, cover.x * pulled(cover.yz, pose));
  }
  float shown = inside(d, s);
  vec3 light = c;
  c = mix(c, c * INK, shown);
  if (uHold.z > 0.) {
    vec2 look = vec2(uLook.x * .16, uLook.y * .13) * uEm;
    float pupil = (length(b - look) - uHold.z) * min(pose.z, pose.w);
    c = mix(c, light * DARK, inside(pupil, s) * shown);
  }
  return d;
}`;

const STROKE_EYE = `
float toSegment(vec2 p, vec2 a, vec2 b) { vec2 d = b - a; return length(p - a - d * clamp(dot(p - a, d) / max(dot(d, d), 1e-7), 0., 1.)); }
float drawnEye(inout vec3 c, vec2 p, int one, vec4 at, vec4 pose, vec4 round_, vec4 lids, float anchor, float s) {
  vec2 q = turned(p - at.xy, -pose.x);
  /* a line closes by flattening */
  float close_ = max(lids.w, 0.), seat = -.05 * 2. * at.w;
  vec2 flat_ = vec2(1. + close_ * .05, 1. - close_ * .92);
  q = (q - vec2(0., seat)) / flat_ + vec2(0., seat);
  vec2 b = (turned((q - vec2(0., anchor)) / pose.zw, -pose.y) + vec2(0., anchor)) / uEm;
  float d = 9., half_ = one == 0 ? uPen.x : uPen.y, closing = one == 0 ? uPen.z : uPen.w;
  vec2 last = vec2(0.);
  for (int i = 0; i < 8; i++) {
    vec4 two = one == 0 ? uPathLeft[i] : uPathRight[i];
    if (i > 0) d = min(d, toSegment(b, last, two.xy));
    d = min(d, toSegment(b, two.xy, two.zw));
    last = two.zw;
  }
  d -= half_;
  if (closing > .01) {
    /* the lower half of a ring */
    vec2 k = b / vec2(.4, .398);
    float ring = b.y > 0. ? 9. : abs(length(k) - 1.) * .4 - half_;
    d = min(d, ring + (1. - closing) * .2);
  }
  float lidded = max(b.y - (at.w - lids.x) / uEm, (-at.w + lids.y) / uEm - b.y);
  if (lids.x + lids.y > .0005) d = max(d, lidded);
  d *= uEm * min(pose.w * flat_.y, 1.);
  c = mix(c, c * INK, inside(d, s));
  if (uHold.z > 0.) {
    vec2 look = vec2(uLook.x * .16, uLook.y * .13);
    float pupil = (length(b - look) - uHold.z / uEm) * uEm * min(pose.w * flat_.y, 1.);
    c = mix(c, c * INK, inside(pupil, s) * uHold.w);
    d = min(d, mix(9., pupil, uHold.w));
  }
  return d;
}`;

export const panelFace = (drawing: PanelDrawing) => `
uniform vec4 uFit;         /* the panel: the height of its middle, half its width and height, one em */
uniform vec4 uCorners[2];  /* corner radii, across and up: top, then bottom */
uniform vec4 uLids[2];     /* upper lid, lower lid, their roundness, blink */
uniform vec4 uHold;        /* where each box is stretched from; size and presence of the pupil */
uniform vec4 uLip;         /* half the mouth's width, half its frame's height, corner, skew */
uniform vec4 uLipMore;     /* upper, lower, depth of the corner, half the thickness of a brow */
uniform vec2 uMouthAt;
${drawing === 'stroke' ? 'uniform vec4 uPathLeft[8], uPathRight[8];\nuniform vec4 uPen;' : ''}
#define uEm (uFit.w * uLook.z)   /* one em of the drawing, which may be shown smaller */
const vec3 INK = vec3(.0175, .252, .495), DARK = vec3(.0085, .030, .050), BROW = vec3(.0115, .0865, .160), LIPS = vec3(.030, .200, .390);
float inside(float d, float s) { return 1. - smoothstep(-s, s, d); }
vec2 turned(vec2 p, float a) { float c = cos(a), s = sin(a); return vec2(c * p.x - s * p.y, s * p.x + c * p.y); }

/* distance to a box with elliptic corners, and which way it grows */
vec3 cornered(vec2 q, vec2 size, vec2 r) {
  vec2 side = vec2(q.x < 0. ? -1. : 1., q.y < 0. ? -1. : 1.), a = abs(q) - size + r;
  if (a.x > 0. && a.y > 0.) {
    vec2 g = a / (r * r);
    float n = length(a / r), k = max(length(g), 1e-5);
    return vec3(n * (n - 1.) / k, g / k * side);
  }
  vec2 e = abs(q) - size;
  return e.x > e.y ? vec3(e.x, side.x, 0.) : vec3(e.y, 0., side.y);
}
/* how far one step in the box goes on the screen, that way */
float pulled(vec2 g, vec4 pose) { return 1. / length(turned(g, pose.y) / pose.zw); }
${drawing === 'stroke' ? STROKE_EYE : SOLID_EYE}

float brow(inout vec3 c, vec2 p, vec4 at, float x, float outwards, float s) {
  float w = p.x - x, a = clamp(w / at.w, -1., 1.), o = a * outwards;
  /* full in its middle, a little heavier towards the temple */
  float ink = uLipMore.w * (.60 + .40 * (1. - a * a)) * (1. + .14 * o);
  float line = at.x - at.y * at.w * a - at.z * a * a;
  float d = length(vec2(w - at.w * a, (p.y - line) * inversesqrt(1. + at.y * at.y))) - ink;
  c = mix(c, BROW, inside(d, s));
  return d;
}

void brows(inout vec3 c, vec2 p, float s) {
  brow(c, p, uBrows[0], uBrowShift.x, -1., s);
  brow(c, p, uBrows[1], uBrowShift.y, 1., s);
}

float cubic(float a, float b, float c, float d, float t) { float u = 1. - t; return u * u * u * a + 3. * u * u * t * b + 3. * u * t * t * c + t * t * t * d; }
/* a ribbon in a frame of 100 by 80, downwards: its two lips never exchange sides */
float mouth(inout vec3 c, vec2 p, float s) {
  vec2 unit = vec2(uLip.x / 50., uLip.y / 40.), m = (p - uMouthAt) / unit;
  m = vec2(50. + m.x, 40. - m.y);
  float want = clamp((m.x - 5.) / 90., 0., 1.), t = want;
  for (int i = 0; i < 2; i++) t = clamp(t + (want - (.733 * t * (1. - t) * (1. - t) + 2.267 * t * t * (1. - t) + t * t * t)) * 1.1, 0., 1.);
  float up = cubic(uLip.z - uLip.w, uLipMore.x - uLip.w, uLipMore.x + uLip.w, uLip.z + uLip.w, t);
  float down = cubic(uLip.z + uLipMore.z - uLip.w, uLipMore.y - uLip.w, uLipMore.y + uLip.w, uLip.z + uLipMore.z + uLip.w, t);
  float d = max(up - m.y, m.y - down) * .90 * unit.y;
  /* its ends are round */
  if (m.x < 5. || m.x > 95.) d = length(vec2((m.x < 5. ? 5. - m.x : m.x - 95.) * unit.x, (m.y - .5 * (up + down)) * unit.y)) - .5 * uLipMore.z * unit.y;
  c = mix(c, c * LIPS, inside(d, s));
  return d;
}

vec3 panel(vec2 p) {
  float s = max(uPixel * .75, .0014);
  vec2 o = p - vec2(0., uFit.x), k = o / uFit.yz;
  /* the light behind the glass: brighter towards the window, deeper at the edges */
  float way = clamp(.5 + .30 * k.x - .36 * k.y, 0., 1.);
  vec3 c = way < .5 ? mix(vec3(.780, .930, 1.02), vec3(.500, .735, .880), way * 2.) : mix(vec3(.500, .735, .880), vec3(.285, .505, .690), way * 2. - 1.);
  c += vec3(.16, .21, .23) * exp(-dot(k, k) * 1.5) * uLook.w * .55;
  float edge = cornered(o, uFit.yz, vec2(.105)).x;
  c *= 1. - .30 * exp(edge / .030);
  /* the lines of the screen, when one is near enough to see them */
  float seen_ = clamp(.0032 / uPixel - .35, 0., 1.);
  c *= 1. - .055 * seen_ * smoothstep(.55, 1., sin(p.y * 520.)) ;
  float near = drawnEye(c, p, 0, uEyes[0], uSockets[0], uCorners[0], uLids[0], uHold.x, s);
  near = min(near, drawnEye(c, p, 1, uEyes[1], uSockets[1], uCorners[1], uLids[1], uHold.y, s));
  near = min(near, mouth(c, p, s));
  brows(c, p, s);
  /* ink and light: a blue breath around what is drawn */
  float halo = exp(-max(near, 0.) / .020) * .24 * uLook.w * smoothstep(-.002, .002, near);
  return mix(c, c * vec3(.16, .52, .80), halo);
}
`;
