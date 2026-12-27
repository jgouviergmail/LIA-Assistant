/*
 * eyes_core - the repertoire: scenes, the motions they use, and what each state shows.
 *
 * A scene is a list of steps. A step holds an expression for a time, says where to look
 * (hundredths of the gaze range; negative is left, or up), and may add a motion, a shape or a
 * flag. Adding a scene is adding its steps here, its name to eyes_scene_id_t, and its row to the
 * table at the end; nothing else changes.
 *
 * Timing is what makes a scene read as alive rather than as a machine: a look is held long
 * enough to be seen (about a second), a move is followed by a pause, a change of direction
 * comes with a blink, and nothing repeats at the pace of a metronome for long.
 */
#include "eyes_internal.h"

#include <stddef.h>

/* A step: duration, expression, look x, look y, motion, shape, flags. */
#define STEP(ms, expr, lx, ly, motion, sprite, flags)                                     \
    {(ms), EYES_EXPR_##expr, EYES_MOTION_##motion, EYES_SPRITE_##sprite, (lx), (ly), (flags)}

#define BLINK EYES_STEP_BLINK
#define STILL EYES_STEP_NO_BLINK
#define FREE EYES_STEP_LOOK_FREE
#define AT_EVENT EYES_STEP_LOOK_EVENT
#define MERGE EYES_STEP_MERGE
#define MIRROR EYES_STEP_MIRROR
#define SLOW EYES_STEP_SLOW
#define OVERLAY EYES_STEP_OVERLAY
#define OFFSTAGE EYES_STEP_OFFSTAGE
#define JUMP EYES_STEP_JUMP
#define SNAP EYES_STEP_SNAP
#define HOLD EYES_STEP_HOLD
#define OOZE EYES_STEP_OOZE

/* --- Scenes played at rest ------------------------------------------------------------------ */

static const eyes_step_t k_look_around[] = {
    STEP(1100, NEUTRAL, -80, -5, NONE, NONE, 0),
    STEP(1300, NEUTRAL, 80, -5, NONE, NONE, BLINK),
    STEP(500, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_curious_peek[] = {
    STEP(1700, CURIOUS, 70, -35, NONE, NONE, 0),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_suspicious_sweep[] = {
    STEP(3200, SUSPICIOUS, 0, 0, SCAN, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_yawn[] = {
    STEP(600, SLEEPY, 0, 5, NONE, NONE, STILL),
    STEP(1300, CLOSED, 0, -20, NONE, NONE, STILL | SLOW),
    STEP(700, SLEEPY, 0, 5, NONE, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_stretch[] = {
    STEP(800, SURPRISED, 0, -45, NONE, NONE, STILL | SLOW),
    STEP(800, JOY, 0, 15, NONE, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_eye_roll[] = {
    STEP(1100, UNIMPRESSED, 0, 0, SPIN, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_double_take[] = {
    STEP(450, NEUTRAL, 75, 0, NONE, NONE, 0),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, 0),
    STEP(950, SURPRISED, 80, 0, NONE, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_happy_bounce[] = {
    STEP(1500, HAPPY, 0, 0, BOUNCE, NONE, STILL),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, 0),
};

static const eyes_step_t k_daydream[] = {
    STEP(3200, SLEEPY, -55, -65, NONE, NONE, SLOW),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
    STEP(400, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_follow_fly[] = {
    STEP(3000, CURIOUS, 0, 0, FLY, NONE, STILL),
    STEP(450, SURPRISED, 0, 0, NONE, NONE, BLINK),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, 0),
};

static const eyes_step_t k_cyclops[] = {
    STEP(450, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(2000, SURPRISED, 0, 0, SCAN, NONE, MERGE | STILL),
    STEP(500, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/*
 * The scenes that use the screen's edges: these two, the periscope and the ghost, further down.
 * The looks of their OFFSTAGE steps are places, not gazes (the lids do not follow them), several
 * times further than a look on the screen (EYES_OFFSTAGE_REACH): 85 down is under the screen and
 * gone, 62 leaves the upper half of the eyes over its lower edge; 127 across is out by a side.
 *
 * Hide and seek: the eyes drop out of sight, are gone a moment (« where did it go? »), come back
 * up just far enough to look over the edge, one eyebrow raised, to one side, to the other, then
 * hop back to their place, pleased with themselves.
 */
static const eyes_step_t k_hide_and_seek[] = {
    STEP(380, NEUTRAL, 0, 85, NONE, NONE, OFFSTAGE | STILL),
    STEP(900, NEUTRAL, 0, 85, NONE, NONE, OFFSTAGE | STILL),
    STEP(800, CURIOUS, 0, 62, NONE, NONE, OFFSTAGE | STILL | SLOW),
    STEP(650, CURIOUS, -10, 62, NONE, NONE, OFFSTAGE | STILL),
    STEP(650, CURIOUS, 10, 62, NONE, NONE, OFFSTAGE | STILL),
    STEP(520, HAPPY, 0, 0, HOP, NONE, STILL),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Off for a walk: a look to one side, the eyes walk out of the screen that way, are gone a
 * moment... and come back by the other side, one eye first, as if the screen went all the way
 * round. Then to their place, and a blink: nothing happened. */
static const eyes_step_t k_walk_around[] = {
    STEP(600, CURIOUS, 70, 0, NONE, NONE, 0),
    STEP(900, NEUTRAL, 127, 0, NONE, NONE, OFFSTAGE | STILL | SLOW),
    STEP(700, NEUTRAL, 127, 0, NONE, NONE, OFFSTAGE | STILL),
    STEP(120, NEUTRAL, -127, 0, NONE, NONE, OFFSTAGE | STILL | JUMP),
    STEP(900, CURIOUS, -92, 0, NONE, NONE, OFFSTAGE | STILL | SLOW),
    STEP(900, NEUTRAL, 0, 0, NONE, NONE, STILL | SLOW),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A look far away: to one side, at nothing in the room, and held (a pose costs the display
 * nothing); two slow blinks without leaving it; a sigh, the eyes sinking under their lids; and
 * back. */
static const eyes_step_t k_far_away[] = {
    STEP(800, NEUTRAL, 74, -12, NONE, NONE, STILL | SLOW),
    STEP(1200, NEUTRAL, 74, -12, NONE, NONE, STILL),
    STEP(400, CLOSED, 74, -12, NONE, NONE, STILL),
    STEP(1000, NEUTRAL, 74, -12, NONE, NONE, STILL),
    STEP(400, CLOSED, 74, -12, NONE, NONE, STILL),
    STEP(700, NEUTRAL, 74, -12, NONE, NONE, STILL),
    STEP(900, WEARY, 62, 16, NONE, NONE, STILL | SLOW),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* An eye on its own light: the device's dot glows in the top right corner of the 1.8's screen
 * (display_out/layer_dot.h), and the face looks up at it, narrows its eyes on it as one reads a
 * dial, and comes back. Played as written: the light does not change corners. On a round screen
 * the dot is at the top, and so is the look (k_check_light_top). */
static const eyes_step_t k_check_light[] = {
    STEP(550, CURIOUS, 82, -88, NONE, NONE, STILL),
    STEP(1100, SUSPICIOUS, 88, -92, NONE, NONE, STILL | SLOW),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* The same, the light at the top of a round screen, in its middle (light_on_top): played in its
 * place, up there, the dial read with the same small move. */
static const eyes_step_t k_check_light_top[] = {
    STEP(550, CURIOUS, 0, -90, NONE, NONE, STILL),
    STEP(1100, SUSPICIOUS, 6, -94, NONE, NONE, STILL | SLOW),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A sneeze: the eyes widen and lift as it comes (« ah... »), shut tight on a jolt (« tchoo! »),
 * open startled at what they did, glance aside to see if anyone noticed. Rare: a face that
 * sneezes every minute is ill. */
static const eyes_step_t k_sneeze[] = {
    STEP(700, SURPRISED, 0, -32, NONE, NONE, STILL | SLOW),
    STEP(520, CLOSED, 0, 14, HOP, NONE, STILL),
    STEP(420, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(650, NEUTRAL, 62, 6, NONE, NONE, 0),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A rally followed from the net: from one side to the other, faster and faster, until the eyes no
 * longer know which way they point (one big, one small, reeling); a shake of the head. */
static const eyes_step_t k_tennis[] = {
    STEP(760, ATTENTIVE, -74, 0, NONE, NONE, STILL),
    STEP(680, ATTENTIVE, 74, 0, NONE, NONE, STILL),
    STEP(560, ATTENTIVE, -74, 0, NONE, NONE, STILL),
    STEP(440, ATTENTIVE, 74, 0, NONE, NONE, STILL),
    STEP(350, ATTENTIVE, -74, 0, NONE, NONE, STILL),
    STEP(280, ATTENTIVE, 74, 0, NONE, NONE, STILL),
    STEP(230, ATTENTIVE, -74, 0, NONE, NONE, STILL),
    STEP(230, ATTENTIVE, 74, 0, NONE, NONE, STILL),
    STEP(1400, WAITING, 0, 0, WOBBLE, NONE, STILL),
    STEP(600, NEUTRAL, 0, 0, SHAKE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Submarine. The eyes go under; one alone comes up over the edge, slowly, tall as a tube; it turns
 * to one side, to the other, then sees the person, and shrinks (« seen! »); down in a hurry. Then
 * both back in their place with a hop, as if they had never left it. */
static const eyes_step_t k_periscope[] = {
    STEP(380, NEUTRAL, 0, 85, NONE, NONE, OFFSTAGE | STILL),
    STEP(700, TAKE, 0, 85, NONE, NONE, OFFSTAGE | STILL | MERGE),
    STEP(1100, TAKE, 0, 56, NONE, NONE, OFFSTAGE | STILL | MERGE | SLOW),
    STEP(800, TAKE, -16, 56, NONE, NONE, OFFSTAGE | STILL | MERGE),
    STEP(900, TAKE, 16, 56, NONE, NONE, OFFSTAGE | STILL | MERGE),
    STEP(420, TINY, 0, 50, NONE, NONE, OFFSTAGE | STILL | MERGE),
    STEP(260, NEUTRAL, 0, 85, NONE, NONE, OFFSTAGE | STILL | MERGE),
    STEP(500, NEUTRAL, 0, 85, NONE, NONE, OFFSTAGE | STILL),
    STEP(520, HAPPY, 0, 0, HOP, NONE, STILL),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A bad thought, narrow-eyed and all to itself; caught at it: two pinpoints, held; then the look
 * goes elsewhere and the face whistles, all innocence; a glance back (still watched); away again. */
static const eyes_step_t k_innocent[] = {
    STEP(1500, SUSPICIOUS, 0, 0, NONE, NONE, STILL),
    STEP(180, TINY, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(520, TINY, 0, 0, NONE, NONE, STILL | SNAP | HOLD),
    STEP(700, UNIMPRESSED, -78, -12, NONE, NONE, STILL | SLOW),
    STEP(1600, UNIMPRESSED, -78, -12, SWAY, NONE, STILL),
    STEP(450, UNIMPRESSED, 45, 0, NONE, NONE, STILL),
    STEP(800, UNIMPRESSED, -78, -12, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Counting sheep: a look to one side for the next one, and it jumps by, the eyes hopping across
 * with it. Two; the third is heavy; at the fourth the eyes no longer open wide, and they shut. A
 * start: where was I? And back. */
static const eyes_step_t k_count_sheep[] = {
    STEP(420, NEUTRAL, -60, 4, NONE, NONE, STILL),
    STEP(520, NEUTRAL, 60, 4, HOP, NONE, STILL),
    STEP(460, NEUTRAL, -60, 6, NONE, NONE, STILL),
    STEP(520, NEUTRAL, 60, 6, HOP, NONE, STILL),
    STEP(620, WEARY, -54, 12, NONE, NONE, STILL | SLOW),
    STEP(520, WEARY, 54, 12, HOP, NONE, STILL | SLOW),
    STEP(820, SLEEPY, -44, 20, NONE, NONE, STILL | SLOW),
    STEP(520, SLEEPY, 40, 22, HOP, NONE, STILL | SLOW),
    STEP(1400, CLOSED, 0, 30, NONE, NONE, STILL | SLOW),
    STEP(700, CURIOUS, -60, 4, NONE, NONE, STILL),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* --- Scenes of rest that take a mood -------------------------------------------------------- */

/* A sigh: the eyes lift as the breath comes in, sink under their lids as it goes out, and stay
 * there a moment. */
static const eyes_step_t k_sigh[] = {
    STEP(700, NEUTRAL, 0, -24, NONE, NONE, STILL | SLOW),
    STEP(1100, WEARY, 0, 28, NONE, NONE, STILL | SLOW),
    STEP(600, WEARY, 0, 20, NONE, NONE, STILL),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Nodding off: the lids come down, the head sinks, sinks... and starts awake, wide-eyed; a look
 * to each side (nobody saw), and back as if nothing had happened. */
static const eyes_step_t k_nod_off[] = {
    STEP(1500, SLEEPY, 0, 26, NONE, NONE, STILL | SLOW),
    STEP(1000, CLOSED, 0, 44, NONE, NONE, STILL | SLOW),
    STEP(300, SURPRISED, 0, -16, NONE, NONE, STILL),
    STEP(480, NEUTRAL, -62, 0, NONE, NONE, 0),
    STEP(480, NEUTRAL, 62, 0, NONE, NONE, 0),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Humming to itself: a slow, contented sway. */
static const eyes_step_t k_hum[] = {
    STEP(3200, CONTENT, 0, -8, SWAY, NONE, 0),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, 0),
};

/* Sulking: turned away, pointedly; a quick glance to see whether anyone is looking; and away
 * again. */
static const eyes_step_t k_sulk[] = {
    STEP(700, SULKY, -74, 10, NONE, NONE, STILL | SLOW),
    STEP(1700, SULKY, -80, 14, NONE, NONE, STILL),
    STEP(380, SULKY, 0, 0, NONE, NONE, STILL),
    STEP(1100, SULKY, -80, 14, NONE, NONE, STILL | SLOW),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* --- Reactions ------------------------------------------------------------------------------ */

static const eyes_step_t k_wink[] = {
    STEP(480, HAPPY, 0, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL | FREE),
    STEP(220, NEUTRAL, 0, 0, NONE, NONE, FREE),
};

static const eyes_step_t k_glance[] = {
    STEP(850, CURIOUS, 0, 0, NONE, NONE, AT_EVENT),
    STEP(200, NEUTRAL, 0, 0, NONE, NONE, FREE),
};

static const eyes_step_t k_annoyed[] = {
    STEP(300, UNIMPRESSED, 0, 0, NONE, NONE, AT_EVENT | STILL),
    STEP(1000, UNIMPRESSED, 65, -20, NONE, NONE, STILL | SLOW),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_angry[] = {
    STEP(1800, ANGRY, 0, 0, TREMBLE, NONE, STILL),
    STEP(500, UNIMPRESSED, 0, 0, NONE, NONE, 0),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_surprised[] = {
    STEP(800, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_laugh[] = {
    STEP(1900, JOY, 0, 0, BOUNCE, NONE, STILL),
    STEP(500, HAPPY, 0, 0, NONE, NONE, 0),
};

static const eyes_step_t k_love[] = {
    STEP(2600, HIDDEN, 0, 0, NONE, HEART, STILL),
    STEP(600, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_pleased[] = {
    STEP(1700, JOY, 0, 0, SWAY, NONE, STILL),
    STEP(500, HAPPY, 0, 0, NONE, NONE, 0),
};

static const eyes_step_t k_dizzy[] = {
    STEP(150, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(0, HIDDEN, 0, 0, WOBBLE, SPIRAL, STILL | EYES_STEP_DIZZY_TIME), /* reeling */
    STEP(700, SLEEPY, 0, 0, SWAY, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_panic[] = {
    STEP(2200, TINY, 0, 0, TREMBLE, DROP, STILL),
    STEP(500, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_startled[] = {
    STEP(450, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(500, ATTENTIVE, -70, 0, NONE, NONE, 0),
    STEP(500, ATTENTIVE, 70, 0, NONE, NONE, 0),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Waking up, three ways (react.c says which), each as long as the others. A face at peace: a
 * sleepy look, a stretch upwards, two blinks (the first is given the time to end: a blink
 * under way is not started again). */
static const eyes_step_t k_wake_up[] = {
    STEP(250, SLEEPY, 0, 15, NONE, NONE, STILL),
    STEP(430, SURPRISED, 0, -45, NONE, NONE, STILL | SLOW),
    STEP(420, HAPPY, 0, 0, NONE, NONE, BLINK),
    STEP(300, ATTENTIVE, 0, 0, NONE, NONE, BLINK),
};

/* A sour or a tired one: one eye opens on whoever it is, and takes its time over them; the
 * other follows only then. */
static const eyes_step_t k_wake_grumpy[] = {
    STEP(650, UNIMPRESSED, 0, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL),
    STEP(450, UNIMPRESSED, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A device moved roughly: wide open at once, a look to each side for what it was. */
static const eyes_step_t k_wake_start[] = {
    STEP(550, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(300, ATTENTIVE, -60, 0, NONE, NONE, 0),
    STEP(300, ATTENTIVE, 60, 0, NONE, NONE, 0),
    STEP(250, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

static const eyes_step_t k_acknowledge[] = {
    STEP(560, HAPPY, 0, 0, NOD, NONE, STILL | FREE),
};

static const eyes_step_t k_goodbye[] = {
    STEP(1040, HAPPY, 0, 0, NOD, NONE, STILL),
    STEP(700, JOY, 0, 0, NONE, NONE, STILL),
};

static const eyes_step_t k_refuse[] = {
    STEP(900, SAD, 0, 10, SHAKE, NONE, STILL),
};

/* One nod over the face of the state. Listening, seen from across a table: "I follow you"; a
 * lookup back with something prepared: « ready when you are ». */
static const eyes_step_t k_listen_nod[] = {
    STEP(520, NEUTRAL, 0, 0, NOD, NONE, OVERLAY | STILL),
};

/* The person touched the screen to cut in: a blink and a nod over the face of the state, « go
 * on ». Nothing takes the place of that face: a conversation is no time for a gag. */
static const eyes_step_t k_yield[] = {
    STEP(520, NEUTRAL, 0, 0, NOD, NONE, OVERLAY | BLINK),
};

/* A sour face, poked: no wink. It looks at the finger from under its lids, then away, slowly,
 * and holds that: « really? ». */
static const eyes_step_t k_side_eye[] = {
    STEP(450, UNIMPRESSED, 0, 0, NONE, NONE, AT_EVENT | STILL),
    STEP(1300, UNIMPRESSED, 85, 8, NONE, NONE, STILL | SLOW),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* « Over to you »: the answer is given. A blink, and the eyes lean in as they will while the
 * person speaks (the listening face, a moment early: bigger, the cheeks up), then wait. Played
 * when nobody speaks: the one beat of a conversation that takes the place of the face. */
static const eyes_step_t k_hand_over[] = {
    STEP(750, LISTENING, 0, 0, NONE, NONE, BLINK),
};

/* A lookup that came back, marked over the face of the state: done, a little hop... */
static const eyes_step_t k_lookup_done[] = {
    STEP(520, NEUTRAL, 0, 0, HOP, NONE, OVERLAY | BLINK),
};

/* ... failed, a short shake of the head (two swings), and nothing of the face of an error. One
 * that came back with something prepared, awaiting a word, is the nod of k_listen_nod. */
static const eyes_step_t k_lookup_failed[] = {
    STEP(600, NEUTRAL, 0, 0, SHAKE, NONE, OVERLAY | STILL),
};

/* A blink over the face of the state: a lookup back while another still runs (the eyes stay on
 * the work), and one of the ways to follow what is said. */
static const eyes_step_t k_blink[] = {
    STEP(260, NEUTRAL, 0, 0, NONE, NONE, OVERLAY | BLINK),
};

/* The head tilted to a side and back, over the listening face: the first part of a sway, let go
 * on its way back (no longer than a nod is: listening costs what it did). */
static const eyes_step_t k_listen_tilt[] = {
    STEP(600, NEUTRAL, 0, 0, SWAY, NONE, OVERLAY | STILL),
};

/* A flick: the eyes are knocked the way the finger went (the event's look is that way), wide
 * with surprise, then shake it off. */
static const eyes_step_t k_flicked[] = {
    STEP(260, SURPRISED, 0, 0, NONE, NONE, AT_EVENT | STILL),
    STEP(600, NEUTRAL, 0, 0, SHAKE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A finger that stays on the face long after the hearts: the eyes shut on a smile and purr (a
 * slow steady pulse), then open, content. */
static const eyes_step_t k_cuddle[] = {
    STEP(2280, JOY, 0, 0, THROB, NONE, STILL),
    STEP(600, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* At rest again after a fall: still wide (« am I in one piece? »), a look down at itself, then
 * the eyes shut on a long breath out, and open glad. */
static const eyes_step_t k_phew[] = {
    STEP(500, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(600, SURPRISED, 0, 60, NONE, NONE, STILL),
    STEP(900, CLOSED, 0, 20, NONE, NONE, STILL | SLOW),
    STEP(600, HAPPY, 0, 0, NONE, NONE, 0),
};

/* Playing dead (shaken on and on, or after a fall; a gag, so at rest only: react.c): crosses for
 * eyes and not a move, long enough to be believed; then one eye opens, alone, to see whether
 * anyone is looking; and the face is back. */
static const eyes_step_t k_play_dead[] = {
    STEP(2000, HIDDEN, 0, 0, NONE, CROSS, STILL),
    STEP(900, SUSPICIOUS, 0, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL),
    STEP(350, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* --- The bond: what the face keeps for someone it knows ------------------------------------- */

/* The first visit of a day: « oh! », a glad hop, a wink. */
static const eyes_step_t k_hello[] = {
    STEP(320, SURPRISED, 0, -10, NONE, NONE, STILL),
    STEP(520, HAPPY, 0, 0, HOP, NONE, STILL),
    STEP(480, HAPPY, 0, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Back after days away, to a glad face: wide eyes, a bounce of joy, hearts. */
static const eyes_step_t k_reunion[] = {
    STEP(350, SURPRISED, 0, 0, NONE, NONE, STILL),
    STEP(1400, JOY, 0, 0, BOUNCE, NONE, STILL),
    STEP(1700, HIDDEN, 0, 0, NONE, HEART, STILL),
    STEP(600, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* ... to a face that missed them: it turns away, pointedly; a glance to see whether they are
 * still there; away again; and it gives in, glad after all. No hearts: not yet. */
static const eyes_step_t k_huff[] = {
    STEP(1000, SULKY, -76, 8, NONE, NONE, STILL | SLOW),
    STEP(380, SULKY, 0, 0, NONE, NONE, STILL),
    STEP(800, SULKY, -76, 8, NONE, NONE, STILL),
    STEP(600, HAPPY, 0, 0, NONE, NONE, BLINK),
    STEP(1200, JOY, 0, 0, SWAY, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Showing off for someone it knows: a wink of one eye, a wink of the other, and a bow. */
static const eyes_step_t k_show_off[] = {
    STEP(440, HAPPY, 0, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL),
    STEP(220, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(440, HAPPY, 0, 0, NONE, NONE, EYES_STEP_WINK_RIGHT | STILL),
    STEP(220, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(520, JOY, 0, 0, HOP, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* A fond look, for someone it knows well: straight at them, and the slow blink a cat gives to
 * who it trusts. */
static const eyes_step_t k_fond[] = {
    STEP(1000, CONTENT, 0, -4, NONE, NONE, STILL),
    STEP(1100, CLOSED, 0, -4, NONE, NONE, STILL | SLOW),
    STEP(900, HAPPY, 0, -4, NONE, NONE, STILL | SLOW),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* The night begins: a yawn, a last drowsy look, and the eyes close on it (the sleep that
 * follows is the state's: nothing here opens them wide again). */
static const eyes_step_t k_good_night[] = {
    STEP(600, SLEEPY, 0, 5, NONE, NONE, STILL),
    STEP(1300, CLOSED, 0, -20, NONE, NONE, STILL | SLOW),
    STEP(900, SLEEPY, 0, 12, NONE, NONE, STILL | SLOW),
};

/* --- The gags ------------------------------------------------------------------------------- */

/*
 * A cartoon's timing, on faces far past the sizes of the others: a beat to announce it, the burst
 * (SNAP: past its place, and ringing), the pose held without a breath (HOLD), then what is left of
 * it. The dark ones play dead for the gallery. None is ever played over a conversation (react.c),
 * and none looks like a state of the device: no gag wears the face of an error.
 */

/* The big take. A wind-up (pressed flat, a beat), the burst (out of its skin, past its place and
 * ringing), held and shivering; then it sinks in: two pinpoints, held; and back, not quite
 * steady. */
static const eyes_step_t k_big_take[] = {
    STEP(150, SQUASHED, 0, 14, NONE, NONE, STILL | SNAP),
    STEP(130, SQUASHED, 0, 14, NONE, NONE, STILL | SNAP | HOLD),
    STEP(450, TAKE, 0, -20, NONE, NONE, STILL | SNAP),
    STEP(750, TAKE, 0, -20, TREMBLE, NONE, STILL | SNAP | HOLD),
    STEP(220, TINY, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(650, TINY, 0, 0, NONE, NONE, STILL | SNAP | HOLD),
    STEP(420, SURPRISED, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* The wolf at a cabaret, for someone it is glad to see. « Oh! »; a wind-up; the eyes leap at the
 * person; hearts, pounding. It catches itself (pinpoints, held), looks away and whistles, all
 * innocence; a glance back to see whether it was seen; away again. */
static const eyes_step_t k_wolf[] = {
    STEP(300, SURPRISED, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(170, SQUASHED, 0, 10, NONE, NONE, STILL | SNAP),
    STEP(620, BULGING, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(1900, HIDDEN, 0, 0, BOUNCE, HEART, STILL),
    STEP(240, TINY, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(600, TINY, 0, 0, NONE, NONE, STILL | SNAP | HOLD),
    STEP(700, UNIMPRESSED, -78, -12, NONE, NONE, STILL | SLOW),
    STEP(1500, UNIMPRESSED, -78, -12, SWAY, NONE, STILL),
    STEP(450, UNIMPRESSED, 45, 0, NONE, NONE, STILL),
    STEP(600, UNIMPRESSED, -78, -12, NONE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Stars after a knock. Flattened by the blow, bounced back too far, then dazed: one eye big and
 * one small, reeling, then the other way round, fixed on nothing, three stars going round over
 * them; a heavy lid, and it shakes it off. */
static const eyes_step_t k_stars[] = {
    STEP(140, SQUASHED, 0, 30, NONE, NONE, STILL | SNAP),
    STEP(260, TAKE, 0, 14, NONE, NONE, STILL | SNAP),
    STEP(800, WAITING, 0, 32, WOBBLE, STAR, STILL),
    STEP(2000, WAITING, 0, 32, NONE, STAR, STILL | MIRROR | HOLD),
    STEP(700, SLEEPY, 0, 28, SWAY, NONE, STILL),
    STEP(600, NEUTRAL, 0, 0, SHAKE, NONE, STILL),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Dark. It dies (« urk », crosses, held); the crosses go out and the soul rises, eyes shut on a
 * smile, swaying, at peace, and thins away to nothing (the top of the screen is the listening
 * dot's: nothing leaves that way). Nothing, for a moment. Then a peek back over the lower edge,
 * to see who is crying; nobody; back in its place, vexed. */
static const eyes_step_t k_ghost[] = {
    STEP(220, TAKE, 0, -14, NONE, NONE, STILL | SNAP),
    STEP(1500, HIDDEN, 0, 0, NONE, CROSS, STILL | SNAP | HOLD),
    STEP(500, JOY, 0, 0, NONE, NONE, STILL),
    STEP(2000, JOY, 0, -85, SWAY, NONE, OFFSTAGE | STILL | SLOW),
    STEP(1800, HIDDEN, 0, -85, SWAY, NONE, OFFSTAGE | STILL | SLOW | OOZE),
    STEP(900, HIDDEN, 0, -85, NONE, NONE, OFFSTAGE | STILL | HOLD),
    STEP(120, CURIOUS, 0, 85, NONE, NONE, OFFSTAGE | STILL | JUMP),
    STEP(900, CURIOUS, 0, 56, NONE, NONE, OFFSTAGE | STILL | SLOW),
    STEP(600, SUSPICIOUS, -12, 56, NONE, NONE, OFFSTAGE | STILL),
    STEP(600, SUSPICIOUS, 12, 56, NONE, NONE, OFFSTAGE | STILL),
    STEP(500, UNIMPRESSED, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(700, UNIMPRESSED, 0, 0, NONE, NONE, STILL | SNAP | HOLD),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* The battery's agony, played to the gallery. Something is wrong; the light goes like a bulb's,
 * off, on, off, lower each time; a last look at the sky; it sinks; one last gasp; dead, held.
 * Then one eye opens, to see whether the cable is coming. No. Dead again. */
static const eyes_step_t k_agony[] = {
    STEP(600, WEARY, 0, 8, NONE, NONE, STILL | SLOW),
    STEP(90, HIDDEN, 0, 8, NONE, NONE, STILL | SNAP),
    STEP(220, WEARY, 0, 8, NONE, NONE, STILL | SNAP),
    STEP(70, HIDDEN, 0, 10, NONE, NONE, STILL | SNAP),
    STEP(90, SLEEPY, 0, 12, NONE, NONE, STILL | SNAP),
    STEP(80, HIDDEN, 0, 12, NONE, NONE, STILL | SNAP),
    STEP(520, SLEEPY, 0, 14, NONE, NONE, STILL | SNAP),
    STEP(900, ATTENTIVE, 0, -46, NONE, NONE, STILL | SLOW),
    STEP(1500, MELTING, 0, 40, NONE, NONE, STILL | SLOW | OOZE),
    STEP(240, TAKE, 0, -10, NONE, NONE, STILL | SNAP),
    STEP(1600, HIDDEN, 0, 0, NONE, CROSS, STILL | SNAP | HOLD),
    STEP(1100, SUSPICIOUS, 60, 0, NONE, NONE, EYES_STEP_WINK_LEFT | STILL),
    STEP(1200, HIDDEN, 0, 0, NONE, CROSS, STILL | SNAP | HOLD),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* Boredom. Not impressed; less and less; the eyes melt and run down to the lower edge (the
 * stage holds them on it, the round one on its arc), where they end as two pools and nothing
 * moves at all. Until something happens: back in one piece, much too fast, and all attention. */
static const eyes_step_t k_melt[] = {
    STEP(1300, UNIMPRESSED, 0, 8, NONE, NONE, STILL | SLOW),
    STEP(1500, SLEEPY, 0, 24, NONE, NONE, STILL | SLOW | OOZE),
    STEP(2600, MELTING, 0, 46, NONE, NONE, STILL | SLOW | OOZE),
    STEP(2600, PUDDLE, 0, 60, NONE, NONE, STILL | SLOW | OOZE),
    STEP(1500, PUDDLE, 0, 60, NONE, NONE, STILL | OOZE | HOLD),
    STEP(260, TAKE, 0, -12, NONE, NONE, STILL | SNAP),
    STEP(500, ATTENTIVE, 0, 0, NONE, NONE, STILL | SNAP),
    STEP(300, NEUTRAL, 0, 0, NONE, NONE, BLINK),
};

/* --- Loops of the states -------------------------------------------------------------------- */

/*
 * Waiting, impatient (« Patiente un peu… »): a look up to one side, as if it were coming from
 * there, a hop; the other side, a hop; back to the person with a blink. The waiting face is a
 * see-saw, one eye big and the other small, and it changes side with the look.
 */
static const eyes_step_t k_loop_connecting[] = {
    STEP(800, WAITING, -70, -62, NONE, NONE, 0),
    STEP(520, WAITING, -70, -62, HOP, NONE, STILL),
    STEP(800, WAITING, -70, -62, NONE, NONE, MIRROR), /* mirrored: the look too, to the right */
    STEP(520, WAITING, -70, -62, HOP, NONE, MIRROR | STILL),
    STEP(700, ATTENTIVE, 0, -10, NONE, NONE, BLINK),
};

/*
 * Starting (« Initialisation… »): a waking up told as a story. Drowsy, the eyes look slowly down
 * to one side, blink heavily, look to the other; then they pop open (« oh! »), smile at the
 * person (« hello »), and are ready. A start is seconds long: it plays once or twice.
 */
static const eyes_step_t k_loop_starting[] = {
    STEP(1200, SLEEPY, -72, 30, NONE, NONE, SLOW),
    STEP(400, SLEEPY, -72, 30, NONE, NONE, BLINK),
    STEP(1200, SLEEPY, 72, 20, NONE, NONE, SLOW),
    STEP(500, SURPRISED, 0, -30, NONE, NONE, STILL),
    STEP(900, HAPPY, 0, 0, NONE, NONE, STILL),
    STEP(800, ATTENTIVE, 0, 0, NONE, NONE, BLINK),
};

/* The same step twice, the second time mirrored: up to one side, then up to the other. */
static const eyes_step_t k_loop_thinking[] = {
    STEP(2200, THINKING, -55, -60, NONE, NONE, BLINK),
    STEP(2200, THINKING, -55, -60, NONE, NONE, MIRROR | BLINK),
};

/*
 * Searching: a look held far to one side, the eye on that side wide; the other side; then two
 * closer, narrowed looks lower down, gliding; then back to the middle, eyes wide: anything?
 */
static const eyes_step_t k_loop_exploring[] = {
    STEP(1100, CURIOUS, 75, -20, NONE, NONE, MIRROR),
    STEP(1100, CURIOUS, 75, -20, NONE, NONE, BLINK),
    STEP(900, FOCUSED, 50, 42, NONE, NONE, SLOW),
    STEP(900, FOCUSED, 50, 42, NONE, NONE, MIRROR | SLOW),
    STEP(600, ATTENTIVE, 0, -8, NONE, NONE, BLINK),
};

/*
 * Computing: eyes up and narrowed, the gaze stepping along a line of figures written in the
 * air, a beat to carry over (one eye screwed up), then the line read back the other way.
 */
static const eyes_step_t k_loop_calculating[] = {
    STEP(360, FOCUSED, -30, -58, NONE, NONE, 0),
    STEP(360, FOCUSED, -10, -63, NONE, NONE, 0),
    STEP(360, FOCUSED, 10, -58, NONE, NONE, 0),
    STEP(360, FOCUSED, 30, -63, NONE, NONE, 0),
    STEP(620, THINKING, 0, -42, NONE, NONE, BLINK),
    STEP(360, FOCUSED, 30, -58, NONE, NONE, 0),
    STEP(360, FOCUSED, 10, -63, NONE, NONE, 0),
    STEP(360, FOCUSED, -10, -58, NONE, NONE, 0),
    STEP(360, FOCUSED, -30, -63, NONE, NONE, 0),
    STEP(620, THINKING, 0, -42, NONE, NONE, MIRROR | BLINK),
};

/*
 * Putting things in order (a lookup that files, sorts or schedules): the eyes wide, looking down
 * at a table; one thing after another is looked at and put in its place with a nod, left, middle,
 * right, a pause after each (a pause costs no frame); then a look at the whole row, pleased.
 */
static const eyes_step_t k_loop_organizing[] = {
    STEP(380, NEUTRAL, -70, 40, NONE, NONE, 0),
    STEP(520, NEUTRAL, -70, 40, NOD, NONE, STILL),
    STEP(300, NEUTRAL, -70, 40, NONE, NONE, STILL),
    STEP(380, NEUTRAL, 0, 40, NONE, NONE, 0),
    STEP(520, NEUTRAL, 0, 40, NOD, NONE, STILL),
    STEP(300, NEUTRAL, 0, 40, NONE, NONE, STILL),
    STEP(380, NEUTRAL, 70, 40, NONE, NONE, 0),
    STEP(520, NEUTRAL, 70, 40, NOD, NONE, STILL),
    STEP(300, NEUTRAL, 70, 40, NONE, NONE, STILL),
    STEP(700, HAPPY, 0, 10, NONE, NONE, BLINK),
};

/*
 * Speaking to someone else (a lookup that writes to someone or calls them): turned to one side,
 * where the other party is, with the eyes of someone talking and nodding along (two nods, a
 * pause, one more); and a look back at the person every round: « I am on it ».
 */
static const eyes_step_t k_loop_communicating[] = {
    STEP(1040, SPEAKING, 80, -6, NOD, NONE, 0),
    STEP(900, SPEAKING, 80, -6, NONE, NONE, BLINK),
    STEP(520, SPEAKING, 80, -6, NOD, NONE, STILL),
    STEP(600, SPEAKING, 80, -6, NONE, NONE, STILL),
    STEP(700, HAPPY, 0, 0, NONE, NONE, BLINK),
};

/*
 * Making something (a lookup that draws or writes something new): the eyes go up, wide, on what
 * is not there yet, and follow it higher as it takes shape, slowly; then the delight of an idea,
 * a little hop with the eyes squeezed by a smile. Straight up, never to a side: a look up to one
 * side then the other is someone thinking.
 */
static const eyes_step_t k_loop_creating[] = {
    STEP(700, ATTENTIVE, 0, -52, NONE, NONE, BLINK),
    STEP(1300, ATTENTIVE, 0, -78, NONE, NONE, SLOW),
    STEP(520, HAPPY, 0, -40, HOP, NONE, STILL),
    STEP(240, HAPPY, 0, -40, NONE, NONE, STILL),
};

/*
 * Working on something else (a lookup of no known family): the eyes narrowed, the gaze a little
 * up, and they throb, steady as an engine: work is going on. Told at a glance from thinking
 * (looks held to the sides) and from computing (a gaze stepping along a line).
 */
static const eyes_step_t k_loop_working[] = {
    STEP(2280, FOCUSED, 0, -30, THROB, NONE, 0),
    STEP(2280, FOCUSED, 0, -30, THROB, NONE, BLINK),
};

/* --- Tables --------------------------------------------------------------------------------- */

/* A scene's row. It is called by the name of its steps ("k_yawn" without its "k_"), or by a name
 * of its own when another scene has the same steps. */
#define SCENE_AS(name, steps, side)                                                       \
    {(name), (steps), (uint8_t)(sizeof(steps) / sizeof((steps)[0])), (side)}
#define SCENE(steps, side) SCENE_AS(&#steps[2], steps, side)

static const eyes_scene_t k_scenes[] = {
    [EYES_SCENE_LOOK_AROUND] = SCENE(k_look_around, EYES_SIDE_RANDOM),
    [EYES_SCENE_CURIOUS_PEEK] = SCENE(k_curious_peek, EYES_SIDE_RANDOM),
    [EYES_SCENE_SUSPICIOUS_SWEEP] = SCENE(k_suspicious_sweep, EYES_SIDE_RANDOM),
    [EYES_SCENE_YAWN] = SCENE(k_yawn, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_STRETCH] = SCENE(k_stretch, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_EYE_ROLL] = SCENE(k_eye_roll, EYES_SIDE_RANDOM),
    [EYES_SCENE_DOUBLE_TAKE] = SCENE(k_double_take, EYES_SIDE_RANDOM),
    [EYES_SCENE_HAPPY_BOUNCE] = SCENE(k_happy_bounce, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_DAYDREAM] = SCENE(k_daydream, EYES_SIDE_RANDOM),
    [EYES_SCENE_FOLLOW_FLY] = SCENE(k_follow_fly, EYES_SIDE_RANDOM),
    [EYES_SCENE_CYCLOPS] = SCENE(k_cyclops, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_HIDE_AND_SEEK] = SCENE(k_hide_and_seek, EYES_SIDE_RANDOM),
    [EYES_SCENE_WALK_AROUND] = SCENE(k_walk_around, EYES_SIDE_RANDOM),
    [EYES_SCENE_FAR_AWAY] = SCENE(k_far_away, EYES_SIDE_RANDOM),
    [EYES_SCENE_CHECK_LIGHT] = SCENE(k_check_light, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_SNEEZE] = SCENE(k_sneeze, EYES_SIDE_RANDOM),
    [EYES_SCENE_TENNIS] = SCENE(k_tennis, EYES_SIDE_RANDOM),
    [EYES_SCENE_PERISCOPE] = SCENE(k_periscope, EYES_SIDE_RANDOM),
    [EYES_SCENE_INNOCENT] = SCENE(k_innocent, EYES_SIDE_RANDOM),
    [EYES_SCENE_COUNT_SHEEP] = SCENE(k_count_sheep, EYES_SIDE_RANDOM),
    [EYES_SCENE_MELT] = SCENE(k_melt, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_GHOST] = SCENE(k_ghost, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_SIGH] = SCENE(k_sigh, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_NOD_OFF] = SCENE(k_nod_off, EYES_SIDE_RANDOM),
    [EYES_SCENE_HUM] = SCENE(k_hum, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_SULK] = SCENE(k_sulk, EYES_SIDE_RANDOM),
    [EYES_SCENE_SHOW_OFF] = SCENE(k_show_off, EYES_SIDE_RANDOM),
    [EYES_SCENE_FOND] = SCENE(k_fond, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_WINK_LEFT] = SCENE_AS("wink_left", k_wink, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_WINK_RIGHT] = SCENE_AS("wink_right", k_wink, EYES_SIDE_MIRRORED),
    [EYES_SCENE_GLANCE] = SCENE(k_glance, EYES_SIDE_RANDOM),
    [EYES_SCENE_ANNOYED] = SCENE(k_annoyed, EYES_SIDE_RANDOM),
    [EYES_SCENE_ANGRY] = SCENE(k_angry, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_SURPRISED] = SCENE(k_surprised, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LAUGH] = SCENE(k_laugh, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOVE] = SCENE(k_love, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_PLEASED] = SCENE(k_pleased, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_DIZZY] = SCENE(k_dizzy, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_PANIC] = SCENE(k_panic, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_STARTLED] = SCENE(k_startled, EYES_SIDE_RANDOM),
    [EYES_SCENE_WAKE_UP] = SCENE(k_wake_up, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_WAKE_GRUMPY] = SCENE(k_wake_grumpy, EYES_SIDE_RANDOM),
    [EYES_SCENE_WAKE_START] = SCENE(k_wake_start, EYES_SIDE_RANDOM),
    [EYES_SCENE_ACKNOWLEDGE] = SCENE(k_acknowledge, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_GOODBYE] = SCENE(k_goodbye, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_REFUSE] = SCENE(k_refuse, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LISTEN_NOD] = SCENE(k_listen_nod, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_YIELD] = SCENE(k_yield, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_SIDE_EYE] = SCENE(k_side_eye, EYES_SIDE_RANDOM),
    [EYES_SCENE_HAND_OVER] = SCENE(k_hand_over, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOKUP_DONE] = SCENE(k_lookup_done, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOKUP_READY] = SCENE_AS("lookup_ready", k_listen_nod, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOKUP_FAILED] = SCENE(k_lookup_failed, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_BLINK] = SCENE(k_blink, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LISTEN_TILT] = SCENE(k_listen_tilt, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_FLICKED] = SCENE(k_flicked, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_CUDDLE] = SCENE(k_cuddle, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_PHEW] = SCENE(k_phew, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_PLAY_DEAD] = SCENE(k_play_dead, EYES_SIDE_RANDOM),
    [EYES_SCENE_HELLO] = SCENE(k_hello, EYES_SIDE_RANDOM),
    [EYES_SCENE_REUNION] = SCENE(k_reunion, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_HUFF] = SCENE(k_huff, EYES_SIDE_RANDOM),
    [EYES_SCENE_GOOD_NIGHT] = SCENE(k_good_night, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_BIG_TAKE] = SCENE(k_big_take, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_WOLF] = SCENE(k_wolf, EYES_SIDE_RANDOM),
    [EYES_SCENE_STARS] = SCENE(k_stars, EYES_SIDE_RANDOM),
    [EYES_SCENE_AGONY] = SCENE(k_agony, EYES_SIDE_RANDOM),
    [EYES_SCENE_LOOP_CONNECTING] = SCENE(k_loop_connecting, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_THINKING] = SCENE(k_loop_thinking, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_EXPLORING] = SCENE(k_loop_exploring, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_CALCULATING] = SCENE(k_loop_calculating, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_ORGANIZING] = SCENE(k_loop_organizing, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_COMMUNICATING] = SCENE(k_loop_communicating, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_CREATING] = SCENE(k_loop_creating, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_WORKING] = SCENE(k_loop_working, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_LOOP_STARTING] = SCENE(k_loop_starting, EYES_SIDE_AS_WRITTEN),
    [EYES_SCENE_CHECK_LIGHT_TOP] = SCENE(k_check_light_top, EYES_SIDE_AS_WRITTEN),
};

_Static_assert(sizeof(k_scenes) / sizeof(k_scenes[0]) == EYES_SCENE_TOTAL,
               "every scene has its row");

const eyes_scene_t *eyes_scene_get(int id)
{
    if (id < 0 || id >= EYES_SCENE_TOTAL || k_scenes[id].count == 0) {
        return NULL;
    }
    return &k_scenes[id];
}

const char *eyes_scene_name(int scene)
{
    const eyes_scene_t *found = eyes_scene_get(scene);
    return found != NULL ? found->name : "none";
}

/* One cycle, and how far the motion reaches. Slow enough to be followed by the eye. */
/* Reaches in pixels for the motions of the face, a sixth of an eye's height or more: on this
 * screen a few pixels read as the picture trembling, not as a nod (the owner, 17/12: no
 * subtlety). A shiver alone stays small. */
static const eyes_motion_def_t k_motions[] = {
    [EYES_MOTION_NONE] = {1000.0f, 0.0f},
    [EYES_MOTION_BOUNCE] = {420.0f, 21.0f},
    [EYES_MOTION_SHAKE] = {300.0f, 14.0f},
    [EYES_MOTION_NOD] = {520.0f, 13.5f},
    [EYES_MOTION_SWAY] = {1600.0f, 12.0f},
    [EYES_MOTION_TREMBLE] = {1100.0f, 3.0f},
    [EYES_MOTION_SPIN] = {1100.0f, 0.75f},
    [EYES_MOTION_THROB] = {760.0f, 0.9f}, /* its reach: how far it squashes, -1..1 */
    [EYES_MOTION_WOBBLE] = {1400.0f, 22.0f},
    [EYES_MOTION_SCAN] = {3200.0f, 0.70f},
    [EYES_MOTION_READ] = {5200.0f, 0.55f},
    [EYES_MOTION_FLY] = {24000.0f, 0.75f},
    [EYES_MOTION_HOP] = {520.0f, 22.0f},
};

_Static_assert(sizeof(k_motions) / sizeof(k_motions[0]) == EYES_MOTION_COUNT,
               "every motion has its row");

const eyes_motion_def_t *eyes_motion_get(uint8_t motion)
{
    return &k_motions[motion < EYES_MOTION_COUNT ? motion : EYES_MOTION_NONE];
}

/*
 * What each state shows: expression, motion, voice, resting gaze, wander, delays between two
 * moves of the gaze, share of those that come back to the person, entry scene, loop scene.
 */
#define NO_SCENE EYES_SCENE_NONE

static const eyes_state_def_t k_states[] = {
    [EYES_IDLE] = {EYES_EXPR_NEUTRAL, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 0, 70, 50, 0, 0, 0,
                   NO_SCENE, NO_SCENE},
    [EYES_CONNECTING] = {EYES_EXPR_WAITING, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 6, 0, 0, 0, 0,
                         0, NO_SCENE, EYES_SCENE_LOOP_CONNECTING},
    [EYES_ATTENTIVE] = {EYES_EXPR_ATTENTIVE, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 0, 10, 6,
                        1500, 3500, 85, NO_SCENE, NO_SCENE},
    [EYES_HEARING] = {EYES_EXPR_LISTENING, EYES_MOTION_NONE, EYES_SOUND_MIC, 0, 0, 8, 5, 1500,
                      3500, 90, NO_SCENE, NO_SCENE},
    [EYES_THINKING] = {EYES_EXPR_THINKING, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, -50, 0, 0, 0,
                       0, 0, NO_SCENE, EYES_SCENE_LOOP_THINKING},
    [EYES_LOOKUP_READING] = {EYES_EXPR_FOCUSED, EYES_MOTION_READ, EYES_SOUND_NONE, 0, 30, 0, 0,
                             0, 0, 0, NO_SCENE, NO_SCENE},
    [EYES_LOOKUP_EXPLORING] = {EYES_EXPR_CURIOUS, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 0, 0, 0,
                               0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_EXPLORING},
    [EYES_LOOKUP_CALCULATING] = {EYES_EXPR_FOCUSED, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, -58, 0,
                                 0, 0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_CALCULATING},
    [EYES_LOOKUP_ORGANIZING] = {EYES_EXPR_NEUTRAL, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 40, 0,
                                0, 0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_ORGANIZING},
    [EYES_LOOKUP_COMMUNICATING] = {EYES_EXPR_SPEAKING, EYES_MOTION_NONE, EYES_SOUND_NONE, 80, -6,
                                   0, 0, 0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_COMMUNICATING},
    [EYES_LOOKUP_CREATING] = {EYES_EXPR_ATTENTIVE, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, -52, 0,
                              0, 0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_CREATING},
    [EYES_LOOKUP_GENERIC] = {EYES_EXPR_FOCUSED, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, -30, 0, 0,
                             0, 0, 0, NO_SCENE, EYES_SCENE_LOOP_WORKING},
    /* Speaking: the gaze holds on the person (a speaking face speaks to someone), the voice
     * moves the face. */
    [EYES_SPEAKING] = {EYES_EXPR_SPEAKING, EYES_MOTION_NONE, EYES_SOUND_VOICE, 0, 0, 12, 8,
                       2200, 5000, 92, NO_SCENE, NO_SCENE},
    [EYES_ENDING] = {EYES_EXPR_HAPPY, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 0, 10, 8, 1500, 3500,
                     85, EYES_SCENE_GOODBYE, NO_SCENE},
    [EYES_ERROR] = {EYES_EXPR_SAD, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 40, 20, 10, 1800, 3600,
                    0, EYES_SCENE_REFUSE, NO_SCENE},
    [EYES_SLEEP] = {EYES_EXPR_CLOSED, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 20, 0, 0, 0, 0, 0,
                    NO_SCENE, NO_SCENE},
    [EYES_STARTING] = {EYES_EXPR_SLEEPY, EYES_MOTION_NONE, EYES_SOUND_NONE, 0, 10, 0, 0, 0, 0, 0,
                       NO_SCENE, EYES_SCENE_LOOP_STARTING},
};

_Static_assert(sizeof(k_states) / sizeof(k_states[0]) == EYES_STATE_COUNT,
               "every state has its row");

const eyes_state_def_t *eyes_state_get(eyes_state_t state)
{
    return &k_states[(unsigned)state < EYES_STATE_COUNT ? state : EYES_IDLE];
}

bool eyes_state_converses(eyes_state_t state)
{
    /* Every state is said here to be one or not (no default): a new one does not compile until
     * it is. */
    switch (state) {
    case EYES_CONNECTING:
    case EYES_ATTENTIVE:
    case EYES_HEARING:
    case EYES_THINKING:
    case EYES_LOOKUP_READING:
    case EYES_LOOKUP_EXPLORING:
    case EYES_LOOKUP_CALCULATING:
    case EYES_LOOKUP_ORGANIZING:
    case EYES_LOOKUP_COMMUNICATING:
    case EYES_LOOKUP_CREATING:
    case EYES_LOOKUP_GENERIC:
    case EYES_SPEAKING:
        return true;
    case EYES_IDLE:
    case EYES_ENDING:
    case EYES_ERROR:
    case EYES_SLEEP:
    case EYES_STARTING:
    case EYES_STATE_COUNT:
        break;
    }
    return false;
}
