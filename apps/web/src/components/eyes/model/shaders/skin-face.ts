/**
 * A living face drawn on a body: two wet eyes under their lids, brows and a mouth with its
 * teeth. Every feature is a formula evaluated on the surface, as on BIP's glass, so it stays
 * sharp at any size and turns with the head. Units are the model's, seen from the front.
 *
 * It is a drawn face, not a sculpted one: an eye is a ball of colour and light, a lid is skin
 * that comes down over it, a mouth is a shape that opens. Nothing here imitates anatomy.
 */
import { eachLash, INK_LASHES, LASH } from '../lashes';

export const SKIN_FACE = `
uniform vec4 uFit;       /* the eyes: across, height, half width, half height */
uniform vec4 uFitMore;   /* the mouth: height, half width, half height of its frame; lashes */
uniform vec4 uLip;       /* left, right, corner, skew, as the rig's mouth is written */
uniform vec4 uLipMore;   /* upper, lower, depth of the corner, tongue */
uniform vec2 uTeeth;     /* how far under the lip they start, how much of them shows */
uniform vec2 uMouthAt;   /* travel across and up */
uniform vec3 uBrowInk, uLashInk, uLipInk;

float smoothMax(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return max(a, b) + h * h * h * k / 6.; }
float inside(float d, float s) { return 1. - smoothstep(-s, s, d); }
${LASH}
/* how the light falls on a wet white ball set in the face */
vec3 ballLight(vec2 q, float sky) {
  vec3 n = normalize(vec3(q.x * .62, -1., q.y * .62));
  return daylight(n, sky) * 1.06;
}

/* answers how much the eye covers the body at this point */
float wetEye(inout vec3 c, vec2 p, float side, vec4 lids, vec4 socket, vec4 brow, float shift, float sky, float s) {
  float EX = uFit.x, EZ = uFit.y, RX = uFit.z, RY = uFit.w, k = RX / .25;
  vec2 o = vec2(p.x - side * EX, p.y - EZ) - socket.xy, q = o / socket.zw;
  float u = q.x * side, t2 = (u / RX) * (u / RX), size = min(socket.z, socket.w), line = .034 * k;
  float shut = -.28 * RY + .16 * RY * t2;
  float top = mix(1.16 * RY + lids.z * u * .6, shut, lids.x);
  float low = RY * (mix(-1.16, .52, lids.y) - .8 * lids.y * t2);
  low = mix(low, shut - line, lids.x * lids.x);
  top = max(top, low + line);
  float ball = (length(vec2(q.x / RX, q.y / RY)) - 1.) * min(RX, RY) * .92;
  float d = smoothMax(ball, max(q.y - top, low - q.y), .03 * k) * size;

  /* the eye sits in the face: a warm shade around it, never a grey ring */
  float around = max(d, 0.), below = smoothstep(.2, -1., q.y / RY);
  c *= 1. - exp(-around / (.026 * k)) * vec3(.06, .10, .11) * (1. + .8 * below) * (1. - lids.x);

  /* a lid that comes down is skin with a roundness: darker where it leaves the socket, and a
     fold along the socket once it has come down a little */
  float roof = RY * sqrt(max(1. - t2, 0.)) * .92;
  float lid = inside(ball * size, s) * smoothstep(0., .03 * k, q.y - top);
  float into = clamp((q.y - top) / max(roof - top, .04 * k), 0., 1.);
  c *= 1. - lid * vec3(.07, .11, .12) * into * into;
  float fold = inside(abs(ball * size) - .0050 * k, s) * smoothstep(.18, .62, q.y / RY) * smoothstep(.12, .40, lids.x);
  c *= 1. - fold * vec3(.09, .15, .17);

  float openness = lookShown(lids);
  vec3 white = mix(vec3(.80, .845, .915), vec3(.965, .972, .982), smoothstep(0., .050 * k, -d));
  vec2 gaze = vec2(uLook.x * .27 * RX, uLook.y * .21 * RY), i = q - gaze;
  float turn = 1. - .10 * abs(uLook.x);
  vec2 ir = vec2(.70 * RX * turn, .87 * RY);
  float ring = length(i / ir), iris = (ring - 1.) * min(ir.x, ir.y);
  /* a pupil never swallows its iris: wide open, a ring of colour is left around it */
  vec2 h = q - gaze * 1.06, pr = vec2(.405 * RX * turn, .565 * RY) * clamp(uLook.z, .62, 1.22);
  float pupil = (length(h / pr) - 1.) * min(pr.x, pr.y);
  vec2 at = h - vec2(-.19 * RX, .30 * RY) - uGlint * vec2(.10 * RX, .08 * RY);
  float glint = (length(at / vec2(.130 * RX, .156 * RY)) - 1.) * .13 * RX;
  vec2 at2 = h - vec2(.25 * RX, -.35 * RY) - uGlint * vec2(.06 * RX, .05 * RY);
  float glint2 = (length(at2 / vec2(.085 * RX, .085 * RY)) - 1.) * .085 * RX;

  vec3 e = white;
  float angle = atan(i.y, i.x);
  float fibre = .5 + .30 * sin(angle * 46.) + .20 * sin(angle * 19. + 1.7);
  float lowLit = smoothstep(.95, -.95, i.y / ir.y);
  vec3 blue = mix(vec3(.040, .135, .430), vec3(.155, .420, .850), lowLit);
  /* the light that comes in from above lights the iris below: a pale crescent facing the glint */
  float crescent = smoothstep(.34, .92, ring) * smoothstep(.10, -.85, i.y / ir.y - .40 * i.x / ir.x);
  blue = mix(blue, vec3(.38, .70, 1.), crescent * .58);
  blue *= .90 + .17 * fibre * smoothstep(.22, .78, ring);
  blue = mix(blue, vec3(.012, .030, .115), smoothstep(-.036 * k, -.004 * k, iris) * .88);
  /* the iris sinks around the pupil */
  blue = mix(blue, vec3(.018, .055, .190), inside(pupil - .030 * k, .030 * k) * .55);
  e = mix(e, vec3(.34, .42, .56), inside(iris - .010 * k, .010 * k) * .38 * openness);
  e = mix(e, blue, inside(iris, s) * openness);
  e = mix(e, vec3(.0022, .0026, .0060), inside(pupil, s) * openness);
  e *= ballLight(q / vec2(RX, RY), mix(.75, 1., sky));
  /* the upper lid throws its shade on the ball */
  e *= mix(.60, 1., smoothstep(.0, .34 * RY, top - q.y + .04 * RY));
  e = mix(e, vec3(.97, .985, 1.), inside(glint, s) * openness);
  e = mix(e, vec3(.62, .78, 1.), inside(glint2, s * 2.) * openness * .42);
  /* shut, nothing is left of it but the line of its lashes */
  float cover = inside(d, s) * (1. - smoothstep(.84, .96, lids.x));
  c = mix(c, e, cover);

  /* a cheek that rises folds the skin under the eye */
  float under = inside(abs(q.y - low) * size - .0042 * k, s) * smoothstep(1., .82, abs(u) / RX) * smoothstep(.12, .45, lids.y) * (1. - lids.x);
  c *= 1. - under * vec3(.13, .24, .27);

  /* the line of the lashes follows the upper lid: fine towards the nose, fuller towards the temple */
  float edgeY = min(top, RY * sqrt(max(1. - t2 * .985, 0.)));
  float taper = sqrt(max(1. - t2 * .93, 0.)) * mix(.66, 1.14, smoothstep(-RX, RX, u));
  float ink = abs(q.y - edgeY) / sqrt(1. + 1.1 * t2) - (.0150 + .010 * lids.x) * k * taper;
  ink = max(ink, abs(u) - RX * 1.005);
  float lash = inside(ink * size, s);
  if (uFitMore.w > .5) {
    ${eachLash(INK_LASHES, 'k', distance => `lash = max(lash, inside(${distance} * size, s));`)}
  }
  c = mix(c, uLashInk, lash * .94);

  /* a brow: full towards the temple, thinner towards the nose */
  float w = o.x * side - shift, a = clamp(w / brow.w, -1., 1.);
  float ink2 = lids.w * (.60 + .40 * smoothstep(-1., .25, a)) * (1. - .28 * smoothstep(.55, 1., a));
  float bl = brow.x - brow.y * brow.w * a - brow.z * a * a + (lids.w - ink2) * .75;
  float stroke = length(vec2(w - brow.w * a, (o.y - bl) * inversesqrt(1. + brow.y * brow.y))) - ink2;
  float hairy = inside(stroke, s);
  c = mix(c, uBrowInk * (daylight(vec3(0., -.86, .5), sky) * .9 + .12), hairy);
  return max(cover, max(lash, hairy));
}

float cubic(float a, float b, float c, float d, float t) { float u = 1. - t; return u * u * u * a + 3. * u * u * t * b + 3. * u * t * t * c + t * t * t * d; }

/* the rig writes its mouth in a frame of 100 by 80, downwards; the sheet hangs it by (50, 37.3) */
float lips(inout vec3 c, vec2 p, float sky, float s) {
  vec2 unit = uFitMore.yz / vec2(50., 40.);
  vec2 m = (p - vec2(uMouthAt.x, uFitMore.x + uMouthAt.y)) / unit;
  m = vec2(50. + m.x, 37.3 - m.y);
  float span = uLip.y - uLip.x, want = clamp((m.x - uLip.x) / span, 0., 1.), t = want;
  for (int i = 0; i < 2; i++) t = clamp(t + (want - (.81 * t * (1. - t) * (1. - t) + 2.19 * t * t * (1. - t) + t * t * t)) * 1.1, 0., 1.);
  float tilt = uLip.w, corner = uLip.z;
  float up = cubic(corner - tilt, uLipMore.x - tilt, uLipMore.x + tilt, corner + tilt, t);
  float down = cubic(corner + uLipMore.z - tilt, uLipMore.y - tilt, uLipMore.y + tilt, corner + uLipMore.z + tilt, t);
  /* a mouth closes on a point at each corner: there its floor comes up to its roof */
  float end = clamp(min(t, 1. - t) / .19, 0., 1.), full = sqrt(max(1. - (1. - end) * (1. - end), 0.));
  down = up + (down - up) * full;
  float beyond = max(uLip.x - m.x, m.x - uLip.y) * unit.x / unit.y, soft = s / unit.y;
  float d = max(max(up - m.y, m.y - down) * .86, beyond);
  float cover = inside(d, soft);
  float tall = max(uLipMore.y - uLipMore.x, 0.) + uLipMore.z, open = smoothstep(4., 11., tall);
  /* the skin folds in around it, and under an open mouth the lower lip catches the light */
  c *= 1. - vec3(.08, .12, .13) * exp(-max(d, 0.) / 3.0);
  float lower = (m.y - down - 4.2) / 2.9;
  float lip = exp(-lower * lower) * smoothstep(.04, .30, min(t, 1. - t)) * open;
  c += vec3(.050, .034, .030) * lip * sky;

  float depth = clamp((m.y - up) / max(down - up, 2.), 0., 1.);
  vec3 e = mix(vec3(.050, .010, .008), vec3(.215, .042, .032), smoothstep(.20, 1., depth));
  /* the tongue: a round of pink that lies on the floor of the mouth, lit on its top */
  float tongue = length(vec2((m.x - 50. - tilt * .5) / 22.5, (m.y - down - 1.5) / max(9.5 * uLipMore.w, .5))) - 1.;
  vec3 pink = vec3(.640, .165, .150) * (.74 + .34 * (1. - depth));
  float lit = (m.y - (down - 6.2 * uLipMore.w)) / 2.4;
  pink += vec3(.10, .045, .045) * exp(-lit * lit);
  e = mix(e, pink, inside(tongue * 6., soft * 1.5) * step(.02, uLipMore.w));
  /* the upper teeth: one band of ivory under the lip, its edge rounder than the lip, lost in
     the shade towards the corners; a mouth rounder than it is wide shows none */
  float arch = 4. * t * (1. - t);
  float tu = up + uTeeth.x * .55, td = up + uTeeth.x + uTeeth.y * mix(.50, 1.04, arch);
  float tooth = max(tu - m.y, m.y - td) * .9;
  float wide = smoothstep(1.5, 2.6, span / max(tall, 3.));
  vec3 ivory = vec3(.905, .885, .815) * mix(.72, 1., smoothstep(tu, tu + 2.4, m.y)) * mix(.60, 1., smoothstep(.03, .30, min(t, 1. - t)));
  e = mix(e, ivory, inside(tooth, soft) * step(.6, uTeeth.y) * wide);
  e *= mix(.82, 1., sky);
  c = mix(c, e, cover);

  /* its line: full along the upper lip, lighter along the lower one, fine towards the corners */
  float upper = smoothstep(1.2, -1.2, m.y - mix(up, down, .5));
  float thin = .50 + .50 * smoothstep(0., .24, min(t, 1. - t));
  float rimLine = abs(d + .35) - (.40 + .46 * mix(upper, 1., 1. - open)) * thin;
  float rim = inside(rimLine, soft);
  c = mix(c, uLipInk, rim * mix(mix(.50, .88, upper), .88, 1. - open));
  /* a smile tucks its corners in */
  float smile = clamp(((uLipMore.x + uLipMore.y) * .5 - corner) / 7., 0., 1.);
  vec2 cl = m - vec2(uLip.x - 1.5, corner - tilt + .6), cr = m - vec2(uLip.y + 1.5, corner + tilt + .6);
  float tuck = min(length(cl / vec2(1.25, 3.4)), length(cr / vec2(1.25, 3.4))) - 1.;
  c *= 1. - inside(tuck * 1.2, soft * 1.5) * smile * vec3(.16, .28, .31);
  return max(cover, rim);
}

/* the whole face over the light of the body; answers how much of the body it hides */
float livingFace(inout vec3 c, vec2 p, float sky) {
  float s = max(uPixel * .75, .0012);
  vec2 q = p - vec2(0., uFit.y), a = vec2(cos(uStretch.y), sin(uStretch.y)), b = vec2(-a.y, a.x);
  q = vec2(0., uFit.y) + a * dot(q, a) / (1. + uStretch.x) + b * dot(q, b) * (1. + uStretch.x);
  float one = wetEye(c, q, -1., uEyes[0], uSockets[0], uBrows[0], uBrowShift.x, sky, s);
  float two = wetEye(c, q, 1., uEyes[1], uSockets[1], uBrows[1], uBrowShift.y, sky, s);
  return max(max(one, two), lips(c, p, sky, s));
}
`;
