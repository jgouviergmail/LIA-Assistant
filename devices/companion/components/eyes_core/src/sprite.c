/*
 * eyes_core - shapes an eye cannot morph into: a heart, a spiral, a drop, a cross, a star.
 *
 * Each shape is described by a rule ("is this point inside?"), sampled once into an 8-bit mask.
 * A mask is then drawn scaled and rotated by walking the destination pixels and reading the
 * mask between its four nearest points.
 */
#include "eyes/eyes_sprites.h"

#include <math.h>
#include <string.h>

#define N EYES_SPRITE_SIZE
/** Samples per mask point and per axis when a mask is generated: its edges are smooth. */
#define SUPERSAMPLE 4
/** Most passes of the small blur that softens a mask's edges: a softness of 12 needs 14. */
#define SOFTEN_MAX_PASSES 16
#define TWO_PI 6.2831853f

/* A rule: is the point (u, v) inside? Both run from -0.5 to 0.5; v grows downwards. */
typedef bool (*inside_fn)(float u, float v);

static bool heart_inside(float u, float v)
{
    /* The classic heart curve (x^2 + y^2 - 1)^3 = x^2 y^3, y upwards, fitted to the mask. */
    const float x = u * 2.5f;
    const float y = 0.1f - v * 2.5f;
    const float a = x * x + y * y - 1.0f;
    return a * a * a - x * x * y * y * y <= 0.0f;
}

static bool spiral_inside(float u, float v)
{
    /* An arm that turns two and three quarter times on its way out, as wide as its gaps. */
    const float radius = 2.0f * sqrtf(u * u + v * v);
    if (radius > 0.97f) {
        return false;
    }
    const float turn = radius * 2.75f - atan2f(v, u) / TWO_PI;
    return turn - floorf(turn) < 0.5f;
}

static bool drop_inside(float u, float v)
{
    /* A disc below, joined to a point above by its two tangents. */
    const float disc_v = 0.14f;
    const float disc_radius = 0.26f;
    const float tip_v = -0.40f;
    const float tangent_v = 0.0148f; /* where the tangents from the tip touch the disc */
    const float slope = 0.5493f;     /* their half opening */
    const float dv = v - disc_v;
    if (u * u + dv * dv <= disc_radius * disc_radius) {
        return true;
    }
    return v >= tip_v && v <= tangent_v && fabsf(u) <= (v - tip_v) * slope;
}

static bool cross_inside(float u, float v)
{
    /* Two bars with round ends, one along each diagonal: the eyes of a drawing that has had it.
     * As wide as an eye at its own size, and as bold as the solid shapes it stands for. */
    const float half_length = 0.555f;
    const float half_width = 0.095f;
    const float along = fabsf(u + v) * 0.70710678f;
    const float across = fabsf(u - v) * 0.70710678f;
    const float past_one = along > half_length ? along - half_length : 0.0f;
    const float past_other = across > half_length ? across - half_length : 0.0f;
    return past_one * past_one + across * across <= half_width * half_width ||
           past_other * past_other + along * along <= half_width * half_width;
}

static bool star_inside(float u, float v)
{
    /* Five points, one up. Folded onto a tenth of a turn by its mirrors (upright, then one on
     * each side of the point at the top), a star is one edge, from a tip to a notch: inside is the
     * side of it the centre is on. No angle is worked out: a mask asks its rule some hundred and
     * fifty thousand times. */
    const float tip = 0.48f;
    const float notch = 0.22f;
    const float cos_tenth = 0.80901699f;
    const float sin_tenth = 0.58778525f;
    float x = fabsf(u);
    float y = -v;
    const float past_right = cos_tenth * x - sin_tenth * y;
    if (past_right > 0.0f) {
        x -= 2.0f * past_right * cos_tenth;
        y += 2.0f * past_right * sin_tenth;
    }
    const float past_left = -cos_tenth * x - sin_tenth * y;
    if (past_left > 0.0f) {
        x += 2.0f * past_left * cos_tenth;
        y += 2.0f * past_left * sin_tenth;
    }
    x = fabsf(x);
    return (notch * cos_tenth - tip) * x - notch * sin_tenth * (y - tip) >= 0.0f;
}

static void bake(uint8_t *mask, inside_fn inside)
{
    /* Sample positions are counted from the mask's centre, so a mirrored point is sampled at
     * exactly the mirrored position: a symmetric rule gives a symmetric mask. */
    const float step = 1.0f / (float)(2 * SUPERSAMPLE * N);
    for (int row = 0; row < N; row++) {
        for (int col = 0; col < N; col++) {
            int hits = 0;
            for (int sub_y = 0; sub_y < SUPERSAMPLE; sub_y++) {
                const float v =
                    (float)(2 * (SUPERSAMPLE * row + sub_y) + 1 - SUPERSAMPLE * N) * step;
                for (int sub_x = 0; sub_x < SUPERSAMPLE; sub_x++) {
                    const float u =
                        (float)(2 * (SUPERSAMPLE * col + sub_x) + 1 - SUPERSAMPLE * N) * step;
                    hits += inside(u, v) ? 1 : 0;
                }
            }
            mask[row * N + col] = (uint8_t)((hits * 255) / (SUPERSAMPLE * SUPERSAMPLE));
        }
    }
}

/* One pass of a small blur (a quarter, a half, a quarter), along the lines then the columns. */
static void soften_once(uint8_t *mask)
{
    uint8_t line[N];
    for (int row = 0; row < N; row++) {
        uint8_t *p = mask + row * N;
        memcpy(line, p, N);
        for (int col = 0; col < N; col++) {
            const int before = col > 0 ? line[col - 1] : 0;
            const int after = col < N - 1 ? line[col + 1] : 0;
            p[col] = (uint8_t)((before + 2 * line[col] + after + 2) / 4);
        }
    }
    for (int col = 0; col < N; col++) {
        for (int row = 0; row < N; row++) {
            line[row] = mask[row * N + col];
        }
        for (int row = 0; row < N; row++) {
            const int before = row > 0 ? line[row - 1] : 0;
            const int after = row < N - 1 ? line[row + 1] : 0;
            mask[row * N + col] = (uint8_t)((before + 2 * line[row] + after + 2) / 4);
        }
    }
}

void eyes_sprites_bake(eyes_sprites_t *sprites, float softness)
{
    /*
     * As soft as the eyes: their blur spreads light with a variance of softness^2 / 20. A mask,
     * sampled over each of its points, already spreads it by 1/12; each pass of the small blur
     * adds 1/2.
     */
    const float soft = softness >= 1.0f ? (softness <= 12.0f ? softness : 12.0f) : 1.0f;
    int passes = (int)lroundf(soft * soft / 10.0f - 1.0f / 6.0f);
    passes = passes < 0 ? 0 : (passes > SOFTEN_MAX_PASSES ? SOFTEN_MAX_PASSES : passes);
    static const inside_fn k_rules[EYES_SPRITE_KIND_COUNT] = {
        [EYES_SPRITE_HEART] = heart_inside,
        [EYES_SPRITE_SPIRAL] = spiral_inside,
        [EYES_SPRITE_DROP] = drop_inside,
        [EYES_SPRITE_CROSS] = cross_inside,
        [EYES_SPRITE_STAR] = star_inside,
    };
    for (int kind = EYES_SPRITE_HEART; kind < EYES_SPRITE_KIND_COUNT; kind++) {
        uint8_t *mask = eyes_sprite_mask(sprites, (eyes_sprite_kind_t)kind);
        bake(mask, k_rules[kind]);
        for (int pass = 0; pass < passes; pass++) {
            soften_once(mask);
        }
        /* How far from the centre the mask is lit: turned any way, the shape stays in that disc,
         * which is what it needs redrawn. */
        const float centre = 0.5f * (float)N - 0.5f;
        float reach = 0.0f;
        for (int row = 0; row < N; row++) {
            for (int col = 0; col < N; col++) {
                if (mask[row * N + col] > 0) {
                    reach = fmaxf(reach, hypotf((float)col - centre, (float)row - centre));
                }
            }
        }
        sprites->reach[kind - 1] = reach;
    }
}

/* The pixels a shape may light, before any alignment: [x0, x1) x [y0, y1). */
typedef struct {
    int x0;
    int y0;
    int x1;
    int y1;
} extent_t;

static bool visible(const eyes_sprite_instance_t *instance)
{
    return instance->kind > EYES_SPRITE_NONE && instance->kind < EYES_SPRITE_KIND_COUNT &&
           instance->scale > 0.0f && isfinite(instance->scale) && isfinite(instance->x) &&
           isfinite(instance->y) && isfinite(instance->angle);
}

/* A reading between points is lit when one of its four points is: up to this many mask points
 * beyond the farthest lit point. */
#define READ_REACH 1.5f

/* How far from its centre a mask is lit, in mask points; 0 when the masks do not say. */
static float lit_reach(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance)
{
    return sprites != NULL ? sprites->reach[instance->kind - 1] : 0.0f;
}

/* How far from its centre a shape lights pixels, in screen pixels: its lit disc when the masks
 * say how far they are lit (any turn), its mask's square turned otherwise. */
static float disc_of(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance)
{
    const float reach = lit_reach(sprites, instance);
    return reach > 0.0f ? (reach + READ_REACH) * instance->scale + 0.5f : -1.0f;
}

static extent_t extent_of(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                          float cos_a, float sin_a)
{
    /* The rotated square of the mask, plus the half point a reading between points reaches;
     * or the lit disc, when it is smaller. */
    float half = (0.5f * (float)N + 0.5f) * instance->scale * (fabsf(cos_a) + fabsf(sin_a)) + 0.5f;
    const float disc = disc_of(sprites, instance);
    if (disc > 0.0f && disc < half) {
        half = disc;
    }
    return (extent_t){
        .x0 = (int)floorf(instance->x - half),
        .y0 = (int)floorf(instance->y - half),
        .x1 = (int)ceilf(instance->x + half),
        .y1 = (int)ceilf(instance->y + half),
    };
}

static int clamp_int(int value, int low, int high)
{
    return value < low ? low : (value > high ? high : value);
}

bool eyes_sprite_bounds(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                        int screen_w, int screen_h, eyes_rect_t *out)
{
    if (!visible(instance)) {
        return false;
    }
    const extent_t extent =
        extent_of(sprites, instance, cosf(instance->angle), sinf(instance->angle));
    /* Outwards to even coordinates, then inside the screen. */
    const int x0 = clamp_int(extent.x0 & ~1, 0, screen_w);
    const int y0 = clamp_int(extent.y0 & ~1, 0, screen_h);
    const int x1 = clamp_int((extent.x1 + 1) & ~1, 0, screen_w);
    const int y1 = clamp_int((extent.y1 + 1) & ~1, 0, screen_h);
    if (x1 <= x0 || y1 <= y0) {
        return false;
    }
    *out = (eyes_rect_t){
        .x = (int16_t)x0, .y = (int16_t)y0, .w = (int16_t)(x1 - x0), .h = (int16_t)(y1 - y0)};
    return true;
}

/* How far from its centre a mask may be lit, in mask points: its measured reach, or its corners. */
static float rim_of(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance)
{
    const float reach = lit_reach(sprites, instance);
    return reach > 0.0f ? reach : 0.7071068f * (float)N;
}

float eyes_sprite_change_px(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *presented,
                            const eyes_sprite_instance_t *next)
{
    const bool was = visible(presented);
    const bool is = visible(next);
    if (!was && !is) {
        return 0.0f;
    }
    if (was != is || presented->kind != next->kind) {
        /* It comes, goes or becomes another: the whole of the larger one. */
        const float before = was ? rim_of(sprites, presented) * presented->scale : 0.0f;
        const float after = is ? rim_of(sprites, next) * next->scale : 0.0f;
        return 2.0f * (before > after ? before : after);
    }
    const float moved_x = fabsf(next->x - presented->x);
    const float moved_y = fabsf(next->y - presented->y);
    const float rim = rim_of(sprites, next);
    const float larger_scale = presented->scale > next->scale ? presented->scale : next->scale;
    return (moved_x > moved_y ? moved_x : moved_y) +
           rim * (larger_scale * fabsf(next->angle - presented->angle) +
                  fabsf(next->scale - presented->scale));
}

/*
 * Drawing reads the mask between its four nearest points, in fixed point: a place in the mask is
 * 16.16, the share between two points 12 bits, so the light is worked out in unsigned 32 bits
 * (at most 255 x 4096 x 4096 plus the rounding). Each row is narrowed first to the pixels whose
 * place may fall inside the mask: a turned shape's square of pixels is up to twice its mask, and
 * its corners read nothing.
 */
#define FIX_SHIFT 16
#define FIX_ONE (1 << FIX_SHIFT)
#define SHARE_BITS 12
#define SHARE_ONE (1u << SHARE_BITS)
/* Beyond this a place is far outside the mask whatever the turn: its pixel reads nothing. */
#define FAR_PX 100000.0f

/* Narrows [*from, *to) to the pixels whose place along one axis of the mask, start + step for
 * each pixel after x0, may fall strictly between -1 and N: a pixel of margin each way, every
 * pixel being checked again as it is read. */
static void narrow(float start, float step, int x0, int *from, int *to)
{
    if (step == 0.0f) {
        if (!(start > -1.0f && start < (float)N)) {
            *to = *from;
        }
        return;
    }
    float enter = (float)x0 + (-1.0f - start) / step;
    float leave = (float)x0 + ((float)N - start) / step;
    if (enter > leave) {
        const float swap = enter;
        enter = leave;
        leave = swap;
    }
    enter = enter > -FAR_PX ? (enter < FAR_PX ? enter : FAR_PX) : -FAR_PX;
    leave = leave > -FAR_PX ? (leave < FAR_PX ? leave : FAR_PX) : -FAR_PX;
    const int lowest = (int)floorf(enter) - 1;
    const int highest = (int)ceilf(leave) + 1;
    *from = lowest > *from ? lowest : *from;
    *to = highest < *to ? highest : *to;
}

/* The light read between four points of the mask, given their values and the shares. */
static inline uint32_t blend(uint32_t a, uint32_t b, uint32_t c, uint32_t d, int32_t u, int32_t v)
{
    const uint32_t fu = ((uint32_t)u & (FIX_ONE - 1)) >> (FIX_SHIFT - SHARE_BITS);
    const uint32_t fv = ((uint32_t)v & (FIX_ONE - 1)) >> (FIX_SHIFT - SHARE_BITS);
    const uint32_t top = a * (SHARE_ONE - fu) + b * fu;
    const uint32_t bottom = c * (SHARE_ONE - fu) + d * fu;
    return (top * (SHARE_ONE - fv) + bottom * fv + (1u << (2 * SHARE_BITS - 1))) >>
           (2 * SHARE_BITS);
}

static inline void add_light(uint8_t *pixel, uint32_t lit)
{
    if (lit > 0u) {
        const uint32_t sum = *pixel + lit;
        *pixel = sum > 255u ? 255u : (uint8_t)sum;
    }
}

/* Pixels [from, to) of a row, each read with care: some of its four points may be outside the
 * mask (dark there). */
static void draw_with_care(const uint8_t *mask, uint8_t *row, int from, int to, int32_t u,
                           int32_t v, int32_t du, int32_t dv)
{
    for (int x = from; x < to; x++, u += du, v += dv) {
        if (u <= -FIX_ONE || u >= N * FIX_ONE || v <= -FIX_ONE || v >= N * FIX_ONE) {
            continue;
        }
        const int iu = u >> FIX_SHIFT; /* the point below or left: a floor, also below 0 */
        const int iv = v >> FIX_SHIFT;
        const int at = iv * N + iu;
        const uint32_t a = iu >= 0 && iv >= 0 ? mask[at] : 0u;
        const uint32_t b = iu + 1 < N && iv >= 0 ? mask[at + 1] : 0u;
        const uint32_t c = iu >= 0 && iv + 1 < N ? mask[at + N] : 0u;
        const uint32_t d = iu + 1 < N && iv + 1 < N ? mask[at + N + 1] : 0u;
        add_light(&row[x], blend(a, b, c, d, u, v));
    }
}

/* Pixels [from, to) of a row whose four points are all inside the mask: read straight, and
 * skipped at once where the four are dark (most of a spiral). */
static void draw_inside(const uint8_t *mask, uint8_t *row, int from, int to, int32_t u, int32_t v,
                        int32_t du, int32_t dv)
{
    for (int x = from; x < to; x++, u += du, v += dv) {
        const uint8_t *p = mask + (v >> FIX_SHIFT) * N + (u >> FIX_SHIFT);
        const uint32_t a = p[0];
        const uint32_t b = p[1];
        const uint32_t c = p[N];
        const uint32_t d = p[N + 1];
        if ((a | b | c | d) != 0u) {
            add_light(&row[x], blend(a, b, c, d, u, v));
        }
    }
}

static int64_t floor_div(int64_t a, int64_t b)
{
    const int64_t q = a / b;
    return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q;
}

static int64_t ceil_div(int64_t a, int64_t b)
{
    const int64_t q = a / b;
    return (a % b != 0 && ((a < 0) == (b < 0))) ? q + 1 : q;
}

/* Narrows the steps [*first, *last] of a row so that place + step x k stays in [low, high],
 * worked out exactly in integers: no read inside them can leave the mask. */
static void keep_between(int32_t place, int32_t step, int32_t low, int32_t high, int32_t *first,
                         int32_t *last)
{
    int64_t from;
    int64_t to;
    if (step == 0) {
        from = place >= low && place <= high ? INT32_MIN : 1;
        to = place >= low && place <= high ? INT32_MAX : 0;
    } else if (step > 0) {
        from = ceil_div((int64_t)low - place, step);
        to = floor_div((int64_t)high - place, step);
    } else {
        from = ceil_div((int64_t)high - place, step);
        to = floor_div((int64_t)low - place, step);
    }
    *first = from > *first ? (int32_t)(from < INT32_MAX ? from : INT32_MAX) : *first;
    *last = to < *last ? (int32_t)(to > INT32_MIN ? to : INT32_MIN) : *last;
}

void eyes_sprite_draw(const eyes_sprites_t *sprites, const eyes_sprite_instance_t *instance,
                      const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    if (!visible(instance)) {
        return;
    }
    const float cos_a = cosf(instance->angle);
    const float sin_a = sinf(instance->angle);
    const extent_t extent = extent_of(sprites, instance, cos_a, sin_a);
    const float disc = disc_of(sprites, instance);
    const int x0 = extent.x0 > band->x ? extent.x0 : band->x;
    const int y0 = extent.y0 > band->y ? extent.y0 : band->y;
    const int x1 = extent.x1 < band->x + band->w ? extent.x1 : band->x + band->w;
    const int y1 = extent.y1 < band->y + band->h ? extent.y1 : band->y + band->h;
    if (x1 <= x0 || y1 <= y0) {
        return;
    }
    /* A step of one pixel on screen is this step in the mask (the inverse of scale and turn). */
    const float inverse = 1.0f / instance->scale;
    const float u_per_x = cos_a * inverse;
    const float v_per_x = -sin_a * inverse;
    const float u_per_y = sin_a * inverse;
    const float v_per_y = cos_a * inverse;
    const float centre = 0.5f * (float)N - 0.5f; /* in mask points, a point being at its middle */
    const int32_t du = (int32_t)lroundf(u_per_x * (float)FIX_ONE);
    const int32_t dv = (int32_t)lroundf(v_per_x * (float)FIX_ONE);
    const uint8_t *mask = sprites->mask[instance->kind - 1];
    for (int y = y0; y < y1; y++) {
        const float dx = (float)x0 + 0.5f - instance->x;
        const float dy = (float)y + 0.5f - instance->y;
        const float u_start = dx * u_per_x + dy * u_per_y + centre;
        const float v_start = dx * v_per_x + dy * v_per_y + centre;
        int from = x0;
        int to = x1;
        if (disc > 0.0f) {
            /* Only the part of the row inside the lit disc, a pixel of margin each way. */
            if (fabsf(dy) >= disc) {
                continue;
            }
            const float across = sqrtf(disc * disc - dy * dy);
            const int left = (int)floorf(instance->x - across) - 1;
            const int right = (int)ceilf(instance->x + across) + 1;
            from = left > from ? left : from;
            to = right < to ? right : to;
        }
        narrow(u_start, u_per_x, x0, &from, &to);
        narrow(v_start, v_per_x, x0, &from, &to);
        if (from >= to) {
            continue;
        }
        const float skipped = (float)(from - x0);
        const int32_t u = (int32_t)lroundf((u_start + skipped * u_per_x) * (float)FIX_ONE);
        const int32_t v = (int32_t)lroundf((v_start + skipped * v_per_x) * (float)FIX_ONE);
        uint8_t *row = coverage + (y - band->y) * stride - band->x;
        /* The steps of the row whose four points are all inside the mask, exactly: the reads
         * between two points there need no care. */
        int32_t first = 0;
        int32_t last = to - from - 1;
        const int32_t inside = (N - 1) * FIX_ONE - 1;
        keep_between(u, du, 0, inside, &first, &last);
        keep_between(v, dv, 0, inside, &first, &last);
        if (first > last) {
            draw_with_care(mask, row, from, to, u, v, du, dv);
            continue;
        }
        draw_with_care(mask, row, from, from + first, u, v, du, dv);
        draw_inside(mask, row, from + first, from + last + 1, u + first * du, v + first * dv, du,
                    dv);
        draw_with_care(mask, row, from + last + 1, to, u + (last + 1) * du, v + (last + 1) * dv,
                       du, dv);
    }
}
