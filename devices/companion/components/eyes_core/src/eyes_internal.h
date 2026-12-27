/* eyes_core - declarations shared by the engine's sources; nothing here is public. */
#pragma once

#include "eyes/eyes.h"

/* --- Random numbers: one generator, drawn from in one order, so a seed replays a film. ------ */

uint32_t eyes_rng_seed(uint32_t seed);
uint32_t eyes_rng_next(uint32_t *state);
/** A value in [0, 1). */
float eyes_rng_unit(uint32_t *state);
/** A value in [low, high). */
float eyes_rng_range(uint32_t *state, float low, float high);

/* --- Expressions: where each animated value of an eye goes. --------------------------------- */

typedef struct {
    float sx;         /* width, as a share of the width at rest */
    float sy;         /* height, as a share of the height at rest */
    float radius;     /* corner radius, as a share of the smaller half size */
    float lid_top;    /* see eyes_shape_t */
    float tilt;
    float lid_bottom;
    float curve;
    float dy;         /* vertical offset, in half heights at rest (positive: lower) */
    float bend;       /* bend of the eye, in half heights at rest (positive: middle lower) */
} eyes_expr_eye_t;

typedef struct {
    eyes_expr_eye_t eye[EYES_COUNT];
} eyes_expr_t;

/** An expression; an unknown id answers the neutral one. */
const eyes_expr_t *eyes_expr_get(uint8_t id);

/* --- Scenes: scripts of steps. -------------------------------------------------------------- */

/** A motion a step or a state adds on top of its expression. */
typedef enum {
    EYES_MOTION_NONE = 0,
    EYES_MOTION_BOUNCE,  /* the eyes hop and flatten as they land, as in a laugh */
    EYES_MOTION_SHAKE,   /* left and right: "no" */
    EYES_MOTION_NOD,     /* up and down: "yes" */
    EYES_MOTION_SWAY,    /* slow, left and right: contentment */
    EYES_MOTION_TREMBLE, /* a shiver */
    EYES_MOTION_SPIN,    /* the gaze goes round once per cycle, wide */
    EYES_MOTION_THROB,   /* the eyes squeeze and stretch in turn, steadily: work going on */
    EYES_MOTION_WOBBLE,  /* the face reels in a figure of eight: a head going round, dizzy */
    EYES_MOTION_SCAN,    /* the gaze sweeps left and right */
    EYES_MOTION_READ,    /* the gaze follows lines of text */
    EYES_MOTION_FLY,     /* the gaze follows something that flies around */
    EYES_MOTION_HOP,     /* one hop, as an animator draws it: a crouch, the jump, the landing */
    EYES_MOTION_COUNT,
} eyes_motion_t;

typedef struct {
    float period_ms; /* one cycle; the motion's clock wraps on it, so it never drifts */
    float reach;     /* pixels for the motions that move the eyes, gaze range for the others */
} eyes_motion_def_t;

const eyes_motion_def_t *eyes_motion_get(uint8_t motion);

enum {
    EYES_STEP_BLINK = 1u << 0,      /* both eyes blink as the step starts */
    EYES_STEP_WINK_LEFT = 1u << 1,  /* the left eye stays closed for the step */
    EYES_STEP_WINK_RIGHT = 1u << 2, /* the right eye stays closed for the step */
    EYES_STEP_NO_BLINK = 1u << 3,   /* no blink of its own during the step */
    EYES_STEP_LOOK_FREE = 1u << 4,  /* the step does not say where to look */
    EYES_STEP_LOOK_EVENT = 1u << 5, /* look at where the event happened */
    EYES_STEP_MERGE = 1u << 6,      /* the two eyes become one */
    EYES_STEP_MIRROR = 1u << 7,     /* this step swaps left and right */
    EYES_STEP_DIZZY_TIME = 1u << 8, /* lasts the configured dizziness, not its own duration */
    EYES_STEP_SLOW = 1u << 9,       /* the gaze glides to its place instead of jumping */
    EYES_STEP_OVERLAY = 1u << 10,   /* adds its motion over the face of the state: the
                                       expression, the gaze and the voice stay the state's */
    EYES_STEP_OFFSTAGE = 1u << 11,  /* its look may take the eyes off the screen: it goes
                                       offstage_reach times further, and no edge holds them */
    EYES_STEP_JUMP = 1u << 12,      /* the eyes are where it looks at once: from one side of the
                                       screen to the other, behind it, while they are off it */
    /* The paces of a gag. */
    EYES_STEP_SNAP = 1u << 13,      /* the shape snaps to the step's face: fast, past it, ringing */
    EYES_STEP_HOLD = 1u << 14,      /* the pose is held: no breath moves it */
    EYES_STEP_OOZE = 1u << 15,      /* the shape takes seconds to get there: melting */
};

typedef struct {
    uint16_t duration_ms;
    uint8_t expression; /* eyes_expr_id_t */
    uint8_t motion;     /* eyes_motion_t */
    uint8_t sprite;     /* eyes_sprite_kind_t */
    int8_t look_x;      /* hundredths of the gaze range, -100..100 */
    int8_t look_y;
    uint16_t flags;
} eyes_step_t;

typedef enum {
    EYES_SIDE_AS_WRITTEN = 0,
    EYES_SIDE_MIRRORED, /* always played with left and right swapped */
    EYES_SIDE_RANDOM,   /* swapped or not, drawn each time it starts */
} eyes_scene_side_t;

typedef struct {
    const char *name; /* eyes_scene_name() */
    const eyes_step_t *steps;
    uint8_t count;
    uint8_t side; /* eyes_scene_side_t */
} eyes_scene_t;

/* Scenes callers cannot ask for: they loop for as long as a state lasts. */
enum {
    EYES_SCENE_LOOP_CONNECTING = EYES_SCENE_COUNT,
    EYES_SCENE_LOOP_THINKING,
    EYES_SCENE_LOOP_EXPLORING,
    EYES_SCENE_LOOP_CALCULATING,
    EYES_SCENE_LOOP_ORGANIZING,
    EYES_SCENE_LOOP_COMMUNICATING,
    EYES_SCENE_LOOP_CREATING,
    EYES_SCENE_LOOP_WORKING,
    EYES_SCENE_LOOP_STARTING,
    /* EYES_SCENE_CHECK_LIGHT where the light is at the top (eyes_config_t.light_on_top). */
    EYES_SCENE_CHECK_LIGHT_TOP,
    EYES_SCENE_TOTAL,
};

/** A scene, or NULL when the id names none. */
const eyes_scene_t *eyes_scene_get(int id);

/* --- States: what a conversation state shows. ----------------------------------------------- */

typedef enum {
    EYES_SOUND_NONE = 0,
    EYES_SOUND_MIC,   /* the eyes open with the person's voice */
    EYES_SOUND_VOICE, /* the eyes open with the assistant's voice */
} eyes_sound_t;

typedef struct {
    uint8_t expression;      /* eyes_expr_id_t */
    uint8_t motion;          /* eyes_motion_t, for as long as the state lasts */
    uint8_t sound;           /* eyes_sound_t */
    int8_t look_x;           /* where the gaze rests, hundredths of the gaze range */
    int8_t look_y;
    uint8_t wander_x;        /* how far it wanders around that point, hundredths */
    uint8_t wander_y;
    uint16_t saccade_min_ms; /* 0: the configured delays */
    uint16_t saccade_max_ms;
    uint8_t home_percent;    /* share of the gaze's moves that come back; 0: the configured one */
    int16_t entry_scene;     /* played once as the state starts, or EYES_SCENE_NONE */
    int16_t loop_scene;      /* looped while the state lasts, or EYES_SCENE_NONE */
} eyes_state_def_t;

const eyes_state_def_t *eyes_state_get(eyes_state_t state);

/* --- The mood: what the face feels, and how it leans back to its rest. --------------------- */

/** What something does to the mood, in hundredths of each axis. */
typedef struct {
    int8_t pleasure;
    int8_t arousal;
    int8_t dominance;
    int8_t curiosity;
    int8_t engagement;
} eyes_feel_t;

/** Put the mood at its rest, the hour unknown. */
void eyes_mood_reset(eyes_t *eyes);

/** Let each axis lean back to its rest for `dt_ms`. */
void eyes_mood_update(eyes_t *eyes, float dt_ms);

/** Something is felt: `weight` of it (1 whole, less once it has worn off) moves the mood. */
void eyes_mood_feel(eyes_t *eyes, const eyes_feel_t *felt, float weight);

/**
 * The face the mood gives the eyes at rest (EYES_EXPR_NEUTRAL, _CONTENT, _SULKY or _WEARY), kept
 * until the mood is clearly another. Call it once a frame.
 */
uint8_t eyes_mood_face(eyes_t *eyes);

/**
 * How the mood paces what the face does on its own at rest: the factor on a delay that an
 * arousal of 1 makes `share` shorter (a negative share: longer). 1 in a conversation, whose
 * states keep their own pace.
 */
float eyes_mood_pace(const eyes_t *eyes, float share);

/** Whether a state is a conversation under way, from its opening to the answer's last word. */
bool eyes_state_converses(eyes_state_t state);

/* --- Reactions: what happens to the face, what the face makes of it. ----------------------- */

/** What the face tells apart in what happens to it: finer than an event (a tap on an eye is not
 *  a tap beside it), and wider (a conversation that starts is felt too). */
typedef enum {
    EYES_STIM_POKE = 0, /* a tap on an eye */
    EYES_STIM_BOOP,     /* a tap between the eyes */
    EYES_STIM_CALL,     /* a tap anywhere else: « hey » */
    EYES_STIM_TICKLE,   /* a double tap */
    EYES_STIM_HUG,      /* a finger held on the face */
    EYES_STIM_STROKE,
    EYES_STIM_WHIRL,    /* a circle of the finger, a twirl of the device */
    EYES_STIM_SHAKE,
    EYES_STIM_LIFT,     /* picked up */
    EYES_STIM_DROP,     /* falling */
    EYES_STIM_BUTTON,
    EYES_STIM_FLICK,    /* knocked aside by a finger */
    EYES_STIM_CUDDLE,   /* a finger held on the face, and kept there */
    EYES_STIM_UPSIDE,   /* kept upside down */
    EYES_STIM_RELIEF,   /* at rest again after a fall */
    EYES_STIM_HELLO,    /* the person comes for the first time today */
    EYES_STIM_REUNION,  /* ... after days away */
    EYES_STIM_SURPRISE, /* the day's surprise */
    EYES_STIM_RUNNING_LOW, /* the battery is */
    EYES_STIM_GREETED,  /* a conversation begins */
    EYES_STIM_PARTED,   /* it ends as it should */
    EYES_STIM_FAILED,   /* something went wrong */
    EYES_STIM_COUNT,
} eyes_stimulus_t;

/** Forget everything that repeated. */
void eyes_react_reset(eyes_t *eyes);

/** Let the memory of what repeated grow older by `dt_ms`. */
void eyes_react_update(eyes_t *eyes, float dt_ms);

/**
 * Something happened to the face: its mood feels it (less each time it repeats within its
 * memory), and the scene that answers it is chosen from the mood it found the face in. In a
 * conversation a touch is an interruption: the face yields, and feels nothing.
 *
 * @param zone Where on the face, for a tap on an eye.
 * @return The scene to play, or EYES_SCENE_NONE.
 */
int eyes_react(eyes_t *eyes, eyes_stimulus_t stimulus, eyes_zone_t zone);

/**
 * How sleeping eyes wake: with a start when the device is moved roughly; one eye then the other
 * when the face is sour or tired (the small hours tire it); with a stretch otherwise. The mood
 * shows at rest only: out of it (a conversation begins) they wake the plain way. What wakes
 * them is spent on that: nothing is felt, nothing is counted.
 *
 * @param rough The device was moved roughly, rather than touched or left to wake.
 * @return The scene to play: one of those eyes_scene_wakes() knows.
 */
int eyes_react_wake(eyes_t *eyes, bool rough);

/** Whether a scene is one of the ways sleeping eyes wake. */
bool eyes_scene_wakes(int scene);

/**
 * The little scene a face at rest plays next: drawn among the scenes of rest, each as often as
 * the mood calls for it and the likelier the longer ago it played, never one of the last three.
 */
int eyes_cast_scene(eyes_t *eyes);

/** A scene of rest starts, drawn or not (the yawn of a face that dozes off): it is remembered. */
void eyes_cast_played(eyes_t *eyes, int scene);

/** Every scene of rest as one not seen for long: none is held back. */
void eyes_cast_reset(eyes_t *eyes);

/* --- The acting: how what was decided is moved (acting.c); pose arithmetic only. ----------- */

/** A value that follows another, getting there in about `time_ms` (at once when it is none). The
 *  share of its way it covers in a step is kept in the face for as long as the step lasts, one
 *  for each time in use (eyes_kept_steps_t): any follower is kept, none has to be declared. */
float eyes_follow(eyes_t *eyes, float value, float target, float dt_ms, float time_ms);

/** Put the acting at rest: no eye off its shape, nothing trailing, no look under way. */
void eyes_acting_reset(eyes_t *eyes);

/** Let the eyes wobble back to their shape, and what trails catch up, for one frame. `gaze_y`
 *  is where the face looks, up or down, for its lids to follow. */
void eyes_acting_update(eyes_t *eyes, float dt_ms, float dt_s, float gaze_y);

/** A blow to the shape of one eye (EYES_LEFT or EYES_RIGHT): positive flattens it (wider,
 *  shorter), negative draws it out; it wobbles back, its area kept. However hard, a blow is a
 *  blow: the eye is back to its shape within a second. */
void eyes_acting_blow(eyes_t *eyes, int side, float blow);

/** An eye landed where gravity took it, at these speeds along the width and the height (pixels a
 *  second; 0 where it did not): it flattens against what it fell on. */
void eyes_acting_landed(eyes_t *eyes, int side, float speed_x, float speed_y);

/** What a blow did to one eye of the frame: its half sizes become wider and shorter, or the
 *  reverse, the area kept. An eye fallen against an edge keeps that side where it is: (hold_x,
 *  hold_y) say how much of it an edge holds, -1..1 across (below zero the left edge) and down
 *  (below zero the top), and (*shift_x, *shift_y) how far its centre moves for that. */
void eyes_acting_shape(const eyes_t *eyes, int side, float hold_x, float hold_y, float *hw,
                       float *hh, float *shift_x, float *shift_y);

/** How near the face of an expression is, 1 at rest: eyes it makes wider are nearer, narrower
 *  ones further; eyes it hides are where they were. */
float eyes_acting_depth(const eyes_expr_t *expression);

/** The distance between the eyes' centres now: a face that comes nearer has its eyes part, one
 *  that backs away has them come closer. */
float eyes_acting_spacing(const eyes_t *eyes);

/** By how many pixels the eye that trails in a look to a side is behind: above zero the look goes
 *  right and the left eye trails, below zero the right one does. */
float eyes_acting_lead_px(const eyes_t *eyes);

/** The face decides to look somewhere else on its own, from where its gaze rested to (to_x,
 *  to_y), in shares of the gaze's range: wide enough, the look is acted (a wind-up, a curve). */
void eyes_acting_glance_start(eyes_t *eyes, float from_x, float from_y, float to_x, float to_y);

/** Where the gaze is asked to be this frame on its way to (*x, *y): changed while a look is
 *  being acted, left alone otherwise. */
void eyes_acting_glance(eyes_t *eyes, float dt_ms, float *x, float *y);

/** Nothing is acted any more: the gaze was taken by something else. */
void eyes_acting_glance_stop(eyes_t *eyes);

/* --- The stage: where the eyes may be (stage.c). ------------------------------------------- */

/** Nothing occupied, the eyes on the screen. */
void eyes_stage_reset(eyes_t *eyes);

/** Let the bands the eyes keep out of come to what was asked, and the ways out of the screen
 *  close, for one frame. */
void eyes_stage_update(eyes_t *eyes, float dt_ms);

/**
 * Bring a look within what it may reach: the gaze's range; for a scene that takes the eyes off
 * the screen (`leaves`), as far as it takes through the sides, and through the top or the bottom
 * where nothing is, nor is still going. A look held this way is never ahead of its eyes: when
 * the way opens, they travel it on their own motion.
 */
void eyes_stage_look(const eyes_t *eyes, bool leaves, float *look_x, float *look_y);

/**
 * Keep the eyes of a pose where they may be: on the screen, out of what is occupied, as a pair
 * first (an eye pushed against an edge brings the other along). A scene that takes the eyes off
 * the screen (`leaves`) is let through the ways out that are free; a way something comes to, and
 * every way once the scene no longer asks, closes behind the eyes as they come back.
 */
void eyes_stage_keep(eyes_t *eyes, eyes_pose_t *pose, bool leaves);

/** Whether an eye may be off the screen now: a scene took the eyes there, or they are coming
 *  back. */
bool eyes_stage_away(const eyes_t *eyes);

/** Whether both eyes of a pose are whole within the screen's disc, `inset_px` inside its edge. */
bool eyes_stage_in_disc(const eyes_t *eyes, const eyes_pose_t *pose, float inset_px);

/** The pair at rest, its eyes `spread` apart: two unbent boxes at their size and place of rest. */
void eyes_stage_rest_pair(const eyes_t *eyes, float spread, eyes_pose_t *out);

/**
 * On a round screen: how far the pair at rest, its eyes `spread` apart, may move from its place to
 * either side and up, before coming within `floor_px` of the disc's edge. Gravity's falls land
 * there, on the arc (none goes down the screen: the eyes keep their height but upside down).
 * None when the pair does not fit where it rests (eyes_stage_in_disc).
 */
void eyes_stage_round_rooms(const eyes_t *eyes, float spread, float floor_px, float *room_x,
                            float *room_up);

/* --- The director: decides, each frame, what the face is asked to show. -------------------- */

typedef struct {
    uint8_t expression;
    bool mirror;
    float look_x;   /* where to look, -1..1 (further for a look off the screen) */
    float look_y;
    bool slow_gaze; /* glide there instead of jumping */
    bool offstage;  /* the look may take the eyes off the screen */
    bool jump;      /* be there at once: no way across is shown */
    float offset_x; /* pixels added to both eyes by a scripted motion */
    float offset_y;
    float squash;   /* -1..1: a scripted motion flattens the eyes (positive) or draws them out */
    uint8_t sprite; /* eyes_sprite_kind_t */
    uint8_t sound;  /* eyes_sound_t */
    bool merge;
    bool snap;      /* the shape snaps to its face, past it, and rings */
    bool ooze;      /* ... or takes seconds to get there */
    bool hold;      /* the pose is held: no breath moves it */
} eyes_directive_t;

/** Put the director in its starting state. */
void eyes_director_reset(eyes_t *eyes);

/** Advance scenes, sleep, gaze and blinks; say what this frame shows. */
void eyes_director_update(eyes_t *eyes, float dt_ms, eyes_directive_t *out);

/** How closed a blink holds one eye right now, 0 open .. 1 closed. */
float eyes_blink_amount(const eyes_t *eyes, int side);
