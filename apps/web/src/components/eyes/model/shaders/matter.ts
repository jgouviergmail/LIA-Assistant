/**
 * How each kind of matter answers the studio (`studio.ts`). Every function receives the same
 * surface and gives back light; a body's program only carries the kinds its file names.
 */
import type { BodyKind } from '../body-paints';

/** What every kind may call: the room out of focus, and a soft irregularity of the surface. */
export const MATTER_BASE = `
struct Surface {
  vec3 n, v, r;          /* normal, towards the viewer, mirrored */
  float facing, f;       /* how much it faces the viewer, and what varnish reflects there */
  vec3 colour, deep, edge;
  float gloss, sheen;
  float sky, tint, worn;
  vec2 at;               /* its own coordinates */
  vec3 rest;             /* where it is on the body at rest */
};

/* the same lights, out of focus: what a brushed or a soft surface gives back */
vec3 haze(vec3 r) {
  float key = max(dot(r, normalize(vec3(.62, -.52, .59))), 0.), warm = max(dot(r, normalize(vec3(-.79, -.52, .33))), 0.);
  return mix(vec3(.060, .058, .066), vec3(.40, .45, .54), smoothstep(-.75, .95, r.z))
    + vec3(2.05, 1.98, 1.86) * pow(key, 11.) + vec3(.40, .40, .40) * pow(key, 3.)
    + vec3(.62, .38, .20) * pow(warm, 9.) + vec3(.34) * pow(max(r.z, 0.), 5.);
}

float grain(vec3 p) {
  vec3 q = p * 9.;
  float a = sin(q.x * 1.7 + 1.3 * sin(q.y * 1.1)) * cos(q.z * 1.3 + .7 * q.y);
  float b = sin(q.x * 4.1 - q.z * 3.3 + 1.7) * cos(q.y * 4.7 + q.z * 2.);
  return .6 * a + .4 * b;
}
vec3 rimOf(Surface s, float power) { return s.edge * s.sheen * pow(1. - s.facing, power); }

/* a soft toy: a long light behind each shoulder, a round one before it, a bright thread along its edges */
vec3 shoulders(Surface s) {
  float left = panel(s.r, normalize(vec3(-.58, .52, .62)), vec2(.20, .42), .24);
  float right = panel(s.r, normalize(vec3(.60, .50, .62)), vec2(.20, .42), .24);
  float before = pow(max(dot(s.r, normalize(vec3(-.40, -.45, .80))), 0.), 13.);
  float thread = pow(1. - s.facing, 2.9) * smoothstep(-1.05, .15, s.n.z);
  vec3 other = mix(s.edge, s.colour * 1.9 + vec3(0., .05, .10), .60);
  vec3 out_ = vec3(1., .985, .93) * (left * .70 + right * .56) + vec3(.95, 1., .97) * before * .17;
  out_ += mix(s.edge, other, smoothstep(-.1, .5, s.n.x)) * thread * s.sheen;
  return out_ * s.gloss * mix(.12, 1., s.sky * s.sky) + room(s.r) * s.f * .22 * s.gloss * s.sky;
}
`;

export const MATTER: Readonly<Record<Exclude<BodyKind, 'glass' | 'panel'>, string>> = {
  varnish: `
vec3 varnish(Surface s) {
  vec3 c = mix(s.colour, s.deep, s.tint);
  return c * daylight(s.n, s.sky) + room(s.r) * s.f * s.gloss * mix(.45, 1., s.sky) + rimOf(s, 4.);
}`,
  metal: `
vec3 metal(Surface s) {
  float g = grain(s.rest * 1.6), edge = smoothstep(.56, .95, s.worn), fold = smoothstep(.44, .05, s.worn);
  vec3 c = mix(s.deep, s.colour, clamp(.70 + .12 * g + .55 * edge - .75 * fold - .5 * s.tint, 0., 1.));
  /* a brushed metal is lit by the whole room, and keeps its own colour in what it gives back */
  vec3 seen_ = mix(haze(s.r), room(s.r), clamp(s.gloss + .06 * g, 0., 1.));
  seen_ = mix(seen_, vec3(dot(seen_, vec3(.33, .40, .27))), .45);
  float shade = mix(.14, 1., s.sky * s.sky);
  return c * (seen_ * 1.75 + daylight(s.n, s.sky) * .40) * shade + mix(c, vec3(1.), .25) * seen_ * s.f * .55 * shade + s.edge * s.sheen * edge;
}`,
  enamel: `
vec3 enamel(Surface s) {
  float g = grain(s.rest * 1.9 + 3.);
  vec3 c = mix(s.colour, s.deep, clamp(s.tint + .07 * g, 0., 1.));
  c = mix(c, s.edge, smoothstep(.60, 1., s.worn + .05 * g) * s.sheen);
  c = mix(c, s.deep * .55, smoothstep(.42, .10, s.worn) * .55);
  vec3 coat = mix(haze(s.r), room(s.r), .45);
  coat = mix(coat, coat * c * 2.2, .55);
  return c * daylight(s.n, s.sky) * 1.06 + coat * (s.f * .80 + .020) * s.gloss * mix(.30, 1., s.sky);
}`,
  skin: `
vec3 skin(Surface s) {
  float lit = dot(s.n, KEY) * .62 + .38;
  /* the light that went in comes out redder where the shade begins */
  float turning = smoothstep(-.10, .35, lit) * (1. - smoothstep(.35, 1., lit));
  vec3 c = mix(s.colour, s.edge, s.tint * .78);
  vec3 out_ = c * daylight(s.n, mix(1., s.sky, .80)) * 1.06 * mix(vec3(1., .78, .66), vec3(1.), smoothstep(.0, .62, lit * .7 + .3 * s.sky));
  out_ += s.deep * (turning * .085 + (1. - s.sky) * .10) + s.deep * pow(1. - s.facing, 2.6) * s.sheen;
  return out_ + haze(s.r) * s.f * s.gloss * s.sky;
}`,
  hair: `
vec3 hair(Surface s) {
  /* strands: several widths laid over each other, never the same from one lock to the next */
  float seed = s.tint * 41.;
  float strand = .5 + .28 * sin(s.at.x * 69. + 2.3 * sin(s.at.x * 13. + seed) + .9 * sin(s.at.y * 5.)) + .22 * sin(s.at.x * 163. + 2.9 * sin(s.at.x * 29. + seed * 1.7));
  strand = mix(.5, strand, clamp(.016 / uPixel - .5, 0., 1.));
  vec3 c = mix(s.deep, s.colour, clamp(.66 + .26 * (strand - .5) + .9 * (s.tint - .5) - .42 * smoothstep(.40, .10, s.worn), 0., 1.));
  float gleam = pow(max(dot(s.r, normalize(vec3(.42, -.46, .78))), 0.), 3.), back = pow(max(dot(s.r, normalize(vec3(-.62, -.30, .72))), 0.), 5.);
  vec3 out_ = c * daylight(s.n, s.sky) * mix(.56, 1.14, s.sky);
  out_ += s.edge * (gleam * (.13 + .26 * strand) + back * (.06 + .14 * strand)) * s.gloss * s.sky * s.sky;
  return out_ + rimOf(s, 2.4) * s.sky;
}`,
  cloth: `
vec3 cloth(Surface s) {
  float weave = sin(s.rest.x * 420. + s.rest.z * 160.) * sin(s.rest.z * 420. - s.rest.x * 160.);
  float seenAt = clamp(.007 / uPixel - .6, 0., 1.);
  vec3 c = mix(s.colour, s.deep, clamp(s.tint + smoothstep(.45, .10, s.worn) * .6, 0., 1.)) * (1. + .030 * weave * seenAt);
  /* a seam catches the light */
  c = mix(c, s.edge, smoothstep(.60, .80, s.worn) * .9 * s.sheen);
  return c * daylight(s.n, s.sky) * mix(.80, 1.04, s.sky) + rimOf(s, 2.6) * mix(.3, 1., s.sky) + haze(s.r) * s.f * s.gloss * s.sky;
}`,
  satin: `
vec3 satin(Surface s) {
  vec3 c = mix(s.colour, s.deep, clamp(s.tint + smoothstep(.47, .14, s.worn) * .85, 0., 1.));
  vec3 soft = haze(s.r);
  soft = mix(soft, vec3(dot(soft, vec3(.33, .40, .27))), .7);
  /* its shade is red, not grey: the light goes through the weave */
  vec3 out_ = c * daylight(s.n, s.sky) * 1.02 + s.deep * (1. - s.sky) * .22;
  return out_ + mix(c, vec3(1.), .30) * soft * s.gloss * .26 * mix(.3, 1., s.sky) + room(s.r) * s.f * s.gloss * .7 * s.sky + rimOf(s, 3.) * s.sky;
}`,
  jelly: `
vec3 jelly(Surface s) {
  float lit = dot(s.n, KEY) * .5 + .5;
  /* a soft body glows from inside: its shade is deeper, never grey */
  float into = clamp(.36 + .60 * lit * lit + .24 * s.n.z - .55 * s.tint - .45 * (1. - s.sky), 0., 1.);
  vec3 c = mix(s.deep, s.colour, smoothstep(0., 1., into));
  vec3 out_ = c * (daylight(s.n, s.sky) * .94 + .08);
  return out_ + shoulders(s);
}`,
  pearl: `
vec3 pearl(Surface s) {
  float lit = dot(s.n, KEY) * .5 + .5;
  float into = smoothstep(-.10, .92, .46 + .40 * lit + .26 * s.n.z - .34 * s.tint - .40 * (1. - s.sky));
  vec3 c = mix(s.deep, s.colour, into);
  vec3 out_ = c * (daylight(s.n, s.sky) * .82 + .13);
  /* blue on one side, rose on the other, as the light turns in the shell */
  float rim = pow(1. - s.facing, 1.5), side = s.n.x;
  out_ = mix(out_, vec3(.46, .72, 1.) * (.55 + .45 * s.sky), rim * .72 * s.sheen * smoothstep(.30, -.70, side));
  out_ = mix(out_, s.edge * (.60 + .40 * s.sky), rim * 1.1 * s.sheen * smoothstep(-.15, .75, side));
  return out_ + shoulders(s) * vec3(.62);
}`,
  cloud: `
vec3 cloud(Surface s) {
  float lit = dot(s.n, KEY) * .5 + .5;
  vec3 c = mix(s.colour, s.deep, s.tint);
  c = mix(c, vec3(1., .50, .52), s.at.x * .62);
  /* a cloud has no hard shade: it turns lilac, then blue */
  float shade = clamp(.22 + .62 * lit + .20 * s.n.z - .62 * (1. - s.sky), 0., 1.);
  vec3 out_ = mix(c * mix(vec3(.62, .68, .90), vec3(.62, .84, 1.), s.tint), c, smoothstep(0., 1., shade)) * (.92 + .16 * shade);
  float rim = pow(1. - s.facing, 1.9);
  out_ = mix(out_, s.edge * 1.04, rim * s.sheen * smoothstep(-1.1, .1, s.n.z));
  float before = pow(max(dot(s.r, normalize(vec3(.42, -.48, .77))), 0.), 12.);
  return out_ + (vec3(1., .97, .92) * before * .20 + haze(s.r) * .022) * s.gloss * s.sky;
}`,
  planet: `
vec3 planet(Surface s) {
  float band = sin(s.rest.z * 13. + 1.3 * sin(s.rest.x * 2.7 + s.rest.z * 2.) + .8 * sin(s.rest.y * 3.));
  /* a lagoon lights its heart, night closes on its edges and under its ring */
  float heart = smoothstep(.56, 1., dot(s.n, normalize(vec3(.12, -.96, .18))));
  vec3 c = mix(s.deep, s.colour, clamp(heart * .98 + .05 * band, 0., 1.));
  c = mix(c, vec3(.66, .17, .32), s.at.x * .60);
  vec3 out_ = c * mix(vec3(1.), daylight(s.n, 1.), .55) * mix(.40, 1., smoothstep(-.95, .12, s.n.z)) * mix(.62, 1., s.sky);
  /* a blue sky on its right shoulder, a thread of evening on its left */
  float rim = 1. - s.facing, up = smoothstep(-.7, .3, s.n.z), side = smoothstep(-.35, .35, s.n.x);
  out_ += vec3(.05, .24, .72) * pow(rim, 2.4) * up * side * .55 + vec3(1., .74, .44) * pow(rim, 6.) * up * (1. - side) * .60;
  /* the ring lights it all around its waist */
  out_ += s.edge * s.sheen * s.tint * (.26 + .50 * rim);
  float left = panel(s.r, normalize(vec3(-.58, .35, .68)), vec2(.16, .34), .24);
  float before = pow(max(dot(s.r, normalize(vec3(.26, -.66, .70))), 0.), 20.);
  return out_ + (vec3(1., .94, .82) * left * .42 + vec3(.80, 1., .98) * before * .36 + room(s.r) * s.f * .07) * s.gloss;
}`,
  neon: `
vec3 neon(Surface s) {
  /* a glass tube full of light, read across itself however it runs: dense edges, a milky
     heart, a thread of white on top */
  vec3 along = normalize(vAlong), across = s.v - along * dot(s.v, along);
  float heart = max(dot(s.n, normalize(across + vec3(1e-4))), 0.);
  vec3 c = mix(s.deep, s.colour, smoothstep(.0, .34, heart));
  c = mix(c, s.edge, smoothstep(.48, 1., heart) * .88);
  c += s.colour * .22 * smoothstep(.22, .40, heart) * (1. - smoothstep(.40, .66, heart));
  float thread = panel(s.r, normalize(vec3(.25, -.40, .88)), vec2(1.4, .13), .12);
  return c * (1.02 + .10 * s.n.z) + vec3(1.) * thread * .35 * s.gloss;
}`,
};
