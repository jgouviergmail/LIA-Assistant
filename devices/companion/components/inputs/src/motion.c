/*
 * inputs - motions of the device.
 *
 * Two smoothings of the acceleration: gravity, slow (a tilt is read from it), and the posture
 * right now, over a few samples. What is left once gravity is taken away is how the device is
 * moved: swings of it make a shake; its absence for a while is a rest, and its return after a
 * rest is being picked up. Almost no acceleration at all is a fall.
 */
#include "inputs/motion.h"

#include <math.h>
#include <string.h>

#include "constants.h"

#define PI 3.14159265f
/** A sample after a longer silence than this is taken as coming this long after the last. */
#define MAX_STEP_MS 1000.0f
/** Below this, the gravity seen is too weak to say which way is up (falling, thrown). */
#define ORIENTED_G 0.5f

static float elapsed_ms(uint64_t now_us, uint64_t then_us)
{
    return now_us > then_us ? (float)(now_us - then_us) * 0.001f : 0.0f;
}

static float length3(const float v[3])
{
    return sqrtf(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
}

void motion_config_default(motion_config_t *cfg)
{
    *cfg = (motion_config_t){
        .gravity_ms = INPUTS_GRAVITY_MS,
        .posture_ms = INPUTS_POSTURE_MS,
        .shake_swings = INPUTS_SHAKE_SWINGS,
        .shake_level_g = INPUTS_SHAKE_LEVEL_G,
        .shake_window_ms = INPUTS_SHAKE_WINDOW_MS,
        .shake_quiet_ms = INPUTS_SHAKE_QUIET_MS,
        .freefall_g = INPUTS_FREEFALL_G,
        .freefall_ms = INPUTS_FREEFALL_MS,
        .face_down_cos = INPUTS_FACE_DOWN_COS,
        .face_down_ms = INPUTS_FACE_DOWN_MS,
        .face_up_cos = INPUTS_FACE_UP_COS,
        .face_up_ms = INPUTS_FACE_UP_MS,
        .rest_level_g = INPUTS_REST_LEVEL_G,
        .rest_ms = INPUTS_REST_MS,
        .pickup_tilt_deg = INPUTS_PICKUP_TILT_DEG,
        .pickup_level_g = INPUTS_PICKUP_LEVEL_G,
        .pickup_ms = INPUTS_PICKUP_MS,
        .upside_cos = INPUTS_UPSIDE_COS,
        .upside_ms = INPUTS_UPSIDE_MS,
        .landed_ms = INPUTS_LANDED_MS,
        .landed_within_ms = INPUTS_LANDED_WITHIN_MS,
    };
}

void motion_init(motion_t *motion, const motion_config_t *cfg)
{
    memset(motion, 0, sizeof(*motion));
    motion->cfg = *cfg;
}

static int emit(inputs_event_t out[INPUTS_MAX_EVENTS], int count, inputs_kind_t kind)
{
    if (count < INPUTS_MAX_EVENTS) {
        out[count++] = (inputs_event_t){.kind = kind};
    }
    return count;
}

/* Swings back and forth along any axis: a shake once there are enough of them, recently. */
static int follow_swings(motion_t *m, uint64_t t_us, const float moved[3],
                         inputs_event_t out[INPUTS_MAX_EVENTS], int count)
{
    const motion_config_t *cfg = &m->cfg;
    if (t_us < m->quiet_until) {
        return count;
    }
    const uint64_t window_us = (uint64_t)(cfg->shake_window_ms * 1000.0f);
    for (int axis = 0; axis < 3; axis++) {
        if (fabsf(moved[axis]) < cfg->shake_level_g) {
            continue;
        }
        const int8_t side = moved[axis] > 0.0f ? 1 : -1;
        if (side == m->swing_sign[axis]) {
            continue; /* the same swing, still going */
        }
        m->swing_sign[axis] = side;
        uint8_t kept = m->swings[axis];
        if (kept == MOTION_MAX_SWINGS) {
            memmove(&m->swing_us[axis][0], &m->swing_us[axis][1],
                    (MOTION_MAX_SWINGS - 1) * sizeof(uint64_t));
            kept--;
        }
        m->swing_us[axis][kept++] = t_us;
        m->swings[axis] = kept;
        int recent = 0;
        for (int i = 0; i < kept; i++) {
            recent += t_us - m->swing_us[axis][i] <= window_us ? 1 : 0;
        }
        if (recent >= cfg->shake_swings) {
            count = emit(out, count, INPUTS_SHAKE);
            m->quiet_until = t_us + (uint64_t)(cfg->shake_quiet_ms * 1000.0f);
            memset(m->swings, 0, sizeof(m->swings));
            memset(m->swing_sign, 0, sizeof(m->swing_sign));
            break;
        }
    }
    return count;
}

/* Almost no acceleration for a while: falling. Re-armed once the device weighs again. */
static int follow_fall(motion_t *m, uint64_t t_us, float magnitude,
                       inputs_event_t out[INPUTS_MAX_EVENTS], int count)
{
    const motion_config_t *cfg = &m->cfg;
    if (magnitude < cfg->freefall_g) {
        if (!m->falling) {
            m->falling = true;
            m->falling_since = t_us;
        } else if (!m->fall_reported && elapsed_ms(t_us, m->falling_since) >= cfg->freefall_ms) {
            m->fall_reported = true;
            count = emit(out, count, INPUTS_FREEFALL);
        }
    } else if (magnitude > 2.0f * cfg->freefall_g) {
        if (m->fall_reported) {
            /* The fall is over: what follows may be its landing (follow_landing). */
            m->fell = true;
            m->fell_us = t_us;
        }
        m->falling = false;
        m->fall_reported = false;
    }
    return count;
}

/* After a fall, lying still for a while: landed, said once. Carried about for too long first,
 * the fall is forgotten. */
static int follow_landing(motion_t *m, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS],
                          int count)
{
    const motion_config_t *cfg = &m->cfg;
    if (!m->fell) {
        return count;
    }
    if (m->still && elapsed_ms(t_us, m->still_since) >= cfg->landed_ms) {
        m->fell = false;
        return emit(out, count, INPUTS_LANDED);
    }
    if (elapsed_ms(t_us, m->fell_us) > cfg->landed_within_ms) {
        m->fell = false;
    }
    return count;
}

/* Up towards the bottom of the screen for a while: kept upside down, said once a stay. */
static int follow_upside(motion_t *m, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS],
                         int count)
{
    const motion_config_t *cfg = &m->cfg;
    const float strength = length3(m->gravity);
    if (!(strength >= ORIENTED_G) || !(m->gravity[1] / strength > cfg->upside_cos)) {
        m->upside = false;
        m->upside_reported = false;
        return count;
    }
    if (!m->upside) {
        m->upside = true;
        m->upside_since = t_us;
    } else if (!m->upside_reported && elapsed_ms(t_us, m->upside_since) >= cfg->upside_ms) {
        m->upside_reported = true;
        count = emit(out, count, INPUTS_UPSIDE_DOWN);
    }
    return count;
}

/* The screen turned to the ground for a while, then turned back. */
static int follow_face(motion_t *m, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS],
                       int count)
{
    const motion_config_t *cfg = &m->cfg;
    const float strength = length3(m->gravity);
    if (strength < ORIENTED_G) {
        return count; /* which way is up is not known now: nothing changes */
    }
    const float up_z = m->gravity[2] / strength;
    const bool other_way = m->face_down ? up_z > -cfg->face_up_cos : up_z < -cfg->face_down_cos;
    if (!other_way) {
        m->turning = false;
        return count;
    }
    if (!m->turning) {
        m->turning = true;
        m->turning_since = t_us;
        return count;
    }
    const float needed_ms = m->face_down ? cfg->face_up_ms : cfg->face_down_ms;
    if (elapsed_ms(t_us, m->turning_since) >= needed_ms) {
        m->face_down = !m->face_down;
        m->turning = false;
        count = emit(out, count, m->face_down ? INPUTS_FACE_DOWN : INPUTS_FACE_UP);
    }
    return count;
}

/* Still for a while: at rest, and which way is up is remembered. From rest, tilted or moved
 * for longer than a tap jolts it: picked up. */
static int follow_rest(motion_t *m, uint64_t t_us, float moved_by,
                       inputs_event_t out[INPUTS_MAX_EVENTS], int count)
{
    const motion_config_t *cfg = &m->cfg;
    const bool still = moved_by < cfg->rest_level_g;
    if (still && !m->still) {
        m->still_since = t_us;
    }
    m->still = still;
    if (!m->at_rest) {
        const float strength = length3(m->gravity);
        if (still && strength >= ORIENTED_G &&
            elapsed_ms(t_us, m->still_since) >= cfg->rest_ms) {
            m->at_rest = true;
            m->moving = false;
            for (int i = 0; i < 3; i++) {
                m->rest_up[i] = m->gravity[i] / strength;
            }
        }
        return count;
    }
    bool picked_up = false;
    const float posture = length3(m->posture);
    if (posture >= ORIENTED_G) {
        const float alignment = (m->posture[0] * m->rest_up[0] + m->posture[1] * m->rest_up[1] +
                                 m->posture[2] * m->rest_up[2]) /
                                posture;
        picked_up = alignment < cosf(cfg->pickup_tilt_deg * PI / 180.0f);
    }
    if (moved_by > cfg->pickup_level_g) {
        if (!m->moving) {
            m->moving = true;
            m->moving_since = t_us;
        } else if (elapsed_ms(t_us, m->moving_since) >= cfg->pickup_ms) {
            picked_up = true;
        }
    } else {
        m->moving = false;
    }
    if (picked_up) {
        m->at_rest = false;
        m->moving = false;
        count = emit(out, count, INPUTS_PICKUP);
    }
    return count;
}

int motion_feed(motion_t *m, uint64_t t_us, float ax, float ay, float az,
                inputs_event_t out[INPUTS_MAX_EVENTS])
{
    if (!isfinite(ax) || !isfinite(ay) || !isfinite(az)) {
        return 0;
    }
    const float a[3] = {ax, ay, az};
    if (!m->started) {
        /* The first sample is taken as the posture already there: no transient to react to. */
        m->started = true;
        m->last_us = t_us;
        memcpy(m->gravity, a, sizeof(a));
        memcpy(m->posture, a, sizeof(a));
        m->still = true;
        m->still_since = t_us;
        return 0;
    }
    float dt_ms = elapsed_ms(t_us, m->last_us);
    dt_ms = dt_ms < MAX_STEP_MS ? dt_ms : MAX_STEP_MS;
    m->last_us = t_us > m->last_us ? t_us : m->last_us;
    const float gravity_share = 1.0f - expf(-dt_ms / m->cfg.gravity_ms);
    const float posture_share = 1.0f - expf(-dt_ms / m->cfg.posture_ms);
    float moved[3];
    for (int i = 0; i < 3; i++) {
        m->gravity[i] += (a[i] - m->gravity[i]) * gravity_share;
        m->posture[i] += (a[i] - m->posture[i]) * posture_share;
        moved[i] = a[i] - m->gravity[i];
    }
    int count = follow_swings(m, t_us, moved, out, 0);
    count = follow_fall(m, t_us, length3(a), out, count);
    count = follow_face(m, t_us, out, count);
    count = follow_upside(m, t_us, out, count);
    count = follow_rest(m, t_us, length3(moved), out, count);
    return follow_landing(m, t_us, out, count);
}

void motion_gravity(const motion_t *m, float *gx, float *gy, float *gz)
{
    *gx = m->gravity[0];
    *gy = m->gravity[1];
    *gz = m->gravity[2];
}

void motion_posture(const motion_t *m, float *px, float *py, float *pz)
{
    *px = m->posture[0];
    *py = m->posture[1];
    *pz = m->posture[2];
}

bool motion_still(const motion_t *m)
{
    return m->started && m->still;
}
