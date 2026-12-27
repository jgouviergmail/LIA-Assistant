/*
 * eyes_core - the face: two eyes that live on their own and react to what happens.
 *
 * The caller owns one eyes_t, feeds it what it senses (a finger, a tilt, sound levels), tells it
 * what the companion is doing (a state) and what just happened (an event), and advances it each
 * frame. The engine answers with the rectangles that changed and renders them on request.
 *
 * Three layers decide what the eyes do, in this order of priority:
 *   1. a reaction, played once after an event (a wink, dizziness, a laugh);
 *   2. the conversation state (attentive, hearing, thinking, speaking...);
 *   3. life at rest: blinks, a wandering gaze, breathing, little scenes, sleep.
 *
 * No allocation, no global state, no absolute clock: everything lives in the eyes_t the caller
 * provides, as phases that wrap and ages that are capped, so nothing can overflow with time.
 *
 * Not thread-safe: one task owns an eyes_t and makes every call on it. What other tasks sense or
 * decide reaches that task through a queue.
 */
#pragma once

#include "eyes/eyes_raster.h"
#include "eyes/eyes_spring.h"
#include "eyes/eyes_sprites.h"
#include "eyes/eyes_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Most rectangles one frame can change: the two eyes and the shapes of a gag. */
#define EYES_MAX_SPRITES 3
#define EYES_MAX_FRAME_RECTS (EYES_MAX_DIRTY_RECTS + EYES_MAX_SPRITES)
/** Room for what the face tells apart in what happens to it (eyes_internal.h). */
#define EYES_STIMULUS_SLOTS 24

/** What the companion is doing; drives the second layer. */
typedef enum {
    EYES_IDLE = 0,           /**< Nothing asked: life at rest. */
    EYES_CONNECTING,         /**< A session is being opened. */
    EYES_ATTENTIVE,          /**< Listening, nobody speaks. */
    EYES_HEARING,            /**< The person speaks. */
    EYES_THINKING,           /**< The assistant is about to answer. */
    EYES_LOOKUP_READING,     /**< A lookup that reads. */
    EYES_LOOKUP_EXPLORING,   /**< A lookup that searches around. */
    EYES_LOOKUP_CALCULATING, /**< A lookup that computes. */
    EYES_LOOKUP_ORGANIZING,  /**< A lookup that files, sorts or schedules. */
    EYES_LOOKUP_COMMUNICATING, /**< A lookup that writes or speaks to someone else. */
    EYES_LOOKUP_CREATING,    /**< A lookup that makes something new. */
    EYES_LOOKUP_GENERIC,     /**< Any other lookup. */
    EYES_SPEAKING,           /**< The assistant speaks. */
    EYES_ENDING,             /**< A session just ended. */
    EYES_ERROR,              /**< Something failed. */
    EYES_SLEEP,              /**< Asked to sleep (night hours); only the caller ends it. */
    EYES_STARTING,           /**< The device starts (« Initialisation… »): it wakes up. */
    EYES_STATE_COUNT,
} eyes_state_t;

/** Something that just happened; starts a reaction. */
typedef enum {
    EYES_EV_TAP = 0,
    EYES_EV_DOUBLE_TAP,
    EYES_EV_LONG_PRESS,
    EYES_EV_STROKE,
    EYES_EV_CIRCLE,
    EYES_EV_SHAKE,
    EYES_EV_PICKUP,
    EYES_EV_FREEFALL,
    EYES_EV_FACE_DOWN,
    EYES_EV_FACE_UP,
    EYES_EV_SPIN, /**< The device twirled round. */
    EYES_EV_BUTTON,
    EYES_EV_FLICK,       /**< A short fast swipe: the eyes are knocked the way it went. */
    EYES_EV_TICKLE,      /**< A finger scrubbing, turning back often. */
    EYES_EV_LONG_HOLD,   /**< A finger held on the face that stays on. */
    EYES_EV_UPSIDE_DOWN, /**< The device kept upside down for a while. */
    EYES_EV_LANDED,      /**< The device came to rest after a fall. */
    EYES_EV_HELLO,       /**< The person comes for the first time today (eyes_set_bond). */
    EYES_EV_REUNION,     /**< ... after days away. */
    EYES_EV_SURPRISE,    /**< The day's surprise: something the face does not do otherwise. */
    EYES_EV_BATTERY_LOW, /**< The battery is running low: a face at rest plays it to the gallery,
                              a sleeping one keeps it for whoever wakes it. */
    EYES_EV_KIND_COUNT,
} eyes_event_kind_t;

typedef struct {
    eyes_event_kind_t kind;
    float x;  /**< Where on the screen, for a touch; ignored otherwise. */
    float y;
    float dx; /**< Which way, for a flick: a vector of length 1 (x right, y down). */
    float dy;
} eyes_event_t;

/** What is sensed, frame after frame. Values out of range are brought back into it. */
typedef struct {
    float mic_level;   /**< 0..1: how loud the person is. */
    float voice_level; /**< 0..1: how loud the assistant's voice is. */
    float gravity_x;   /**< -1..1: gravity along the screen's x axis (positive: right side low). */
    float gravity_y;   /**< -1..1: gravity along the screen's y axis (positive: bottom low). */
    float turn_dps;    /**< The device turning, degrees a second (positive: its face turns
                            towards its right edge). From a gyroscope; 0 without one. */
    float spin_dps;    /**< The device turning in the screen's plane (positive: clockwise as
                            seen). From a gyroscope; 0 without one. Its tipping (the top edge
                            going away or coming) moves nothing of the face: the eyes keep their
                            height. */
    bool finger_down;  /**< A finger is on the screen. */
    float finger_x;    /**< Where, in screen pixels. */
    float finger_y;
} eyes_inputs_t;

/**
 * The face's mood: what explains what it does when nothing asks of it. The five axes of the web
 * face's acting context: pleasure, arousal and dominance from -1 to 1, curiosity and engagement
 * from 0 to 1. What happens to the face moves it; left alone, each axis leans back to its rest.
 */
typedef struct {
    float pleasure;   /**< -1 sour .. 1 delighted. */
    float arousal;    /**< -1 drowsy .. 1 excited. */
    float dominance;  /**< -1 cowed .. 1 sure of itself. */
    float curiosity;  /**< 0 .. 1: how much what goes on around draws it. */
    float engagement; /**< 0 alone .. 1 taken up with someone. */
} eyes_mood_t;

/** Which part of the face a screen position is on. */
typedef enum {
    EYES_ZONE_LEFT_EYE = 0,
    EYES_ZONE_RIGHT_EYE,
    EYES_ZONE_BETWEEN,
    EYES_ZONE_ELSEWHERE,
} eyes_zone_t;

/** Expressions: sets of targets the eyes move to. */
typedef enum {
    EYES_EXPR_NEUTRAL = 0,
    EYES_EXPR_HAPPY,
    EYES_EXPR_JOY,
    EYES_EXPR_CURIOUS,
    EYES_EXPR_SUSPICIOUS,
    EYES_EXPR_UNIMPRESSED,
    EYES_EXPR_ANGRY,
    EYES_EXPR_SAD,
    EYES_EXPR_SURPRISED,
    EYES_EXPR_SLEEPY,
    EYES_EXPR_ATTENTIVE,
    EYES_EXPR_LISTENING,
    EYES_EXPR_THINKING,
    EYES_EXPR_FOCUSED,
    EYES_EXPR_SPEAKING,
    EYES_EXPR_WAITING,
    EYES_EXPR_CLOSED,
    EYES_EXPR_TINY,
    EYES_EXPR_HIDDEN,
    EYES_EXPR_CONTENT, /**< At rest, glad: the mood's faces (see eyes_mood_t). */
    EYES_EXPR_SULKY,   /**< At rest, sour. */
    EYES_EXPR_WEARY,   /**< At rest, tired. */
    /* The gags', far past the sizes of the others on purpose. */
    EYES_EXPR_SQUASHED, /**< Pressed flat, wide and low: the wind-up before a burst. */
    EYES_EXPR_TAKE,     /**< Twice as tall, lifted: out of its skin. */
    EYES_EXPR_BULGING,  /**< Both huge: leaping at the viewer. */
    EYES_EXPR_MELTING,  /**< Sagging, under a heavy lid. */
    EYES_EXPR_PUDDLE,   /**< Melted: two flat pools at the bottom of the screen. */
    EYES_EXPR_COUNT,
} eyes_expr_id_t;

/** Scenes: short scripted sequences. The first group plays at rest, the second as reactions. */
typedef enum {
    EYES_SCENE_NONE = -1,
    EYES_SCENE_LOOK_AROUND = 0,
    EYES_SCENE_CURIOUS_PEEK,
    EYES_SCENE_SUSPICIOUS_SWEEP,
    EYES_SCENE_YAWN,
    EYES_SCENE_STRETCH,
    EYES_SCENE_EYE_ROLL,
    EYES_SCENE_DOUBLE_TAKE,
    EYES_SCENE_HAPPY_BOUNCE,
    EYES_SCENE_DAYDREAM,
    EYES_SCENE_FOLLOW_FLY,
    EYES_SCENE_CYCLOPS,
    EYES_SCENE_HIDE_AND_SEEK, /**< Under the screen and gone, then a look over its edge. */
    EYES_SCENE_WALK_AROUND,   /**< Out by one side of the screen, back by the other. */
    EYES_SCENE_FAR_AWAY,      /**< A long look to one side, at nothing: two slow blinks, a sigh. */
    EYES_SCENE_CHECK_LIGHT,   /**< A look up at its own light, where the dot is (its corner, or
                                   the top of a round screen: eyes_config_t.light_on_top). */
    EYES_SCENE_SNEEZE,      /**< Now and then, in any mood. */
    EYES_SCENE_TENNIS,      /**< A rally followed from side to side, faster and faster, to a daze. */
    EYES_SCENE_PERISCOPE,   /**< Under the screen; one eye comes up, tall as a tube, looks round,
                                 is seen and dives. */
    EYES_SCENE_INNOCENT,    /**< Caught thinking of something: pinpoints, then it looks away and
                                 whistles. */
    EYES_SCENE_COUNT_SHEEP, /**< Sheep jump by, one after the other, until it sleeps over them. */
    EYES_SCENE_MELT,        /**< Boredom: the eyes melt to a puddle, until something happens. */
    EYES_SCENE_GHOST,       /**< It dies, of nothing; its soul goes up; a peek back to see who is
                                 crying. Seldom at rest; shaken on and on, or after a fall, too. */
    EYES_SCENE_MOOD_FIRST, /**< From here, scenes of rest that take a mood: a face at peace plays
                                none of them. */
    EYES_SCENE_SIGH = EYES_SCENE_MOOD_FIRST, /**< Sour, or weary. */
    EYES_SCENE_NOD_OFF,    /**< Tired: the head drops, and starts awake. */
    EYES_SCENE_HUM,        /**< Glad: a contented sway. */
    EYES_SCENE_SULK,       /**< Sour: turned away, with a glance to see if anyone is looking. */
    EYES_SCENE_BOND_FIRST, /**< From here, scenes of rest kept for someone the face knows
                                (eyes_set_bond): a face that knows nobody plays none of them. */
    EYES_SCENE_SHOW_OFF = EYES_SCENE_BOND_FIRST, /**< Knows them a little: a wink, the other, a bow. */
    EYES_SCENE_FOND,       /**< Knows them well: a long look and a slow blink. */
    EYES_SCENE_IDLE_COUNT, /**< Scenes before this one are drawn at rest, by the mood. */
    EYES_SCENE_WINK_LEFT = EYES_SCENE_IDLE_COUNT,
    EYES_SCENE_WINK_RIGHT,
    EYES_SCENE_GLANCE,
    EYES_SCENE_ANNOYED,
    EYES_SCENE_ANGRY,
    EYES_SCENE_SURPRISED,
    EYES_SCENE_LAUGH,
    EYES_SCENE_LOVE,
    EYES_SCENE_PLEASED,
    EYES_SCENE_DIZZY,
    EYES_SCENE_PANIC,
    EYES_SCENE_STARTLED,
    EYES_SCENE_WAKE_UP,     /**< Sleeping eyes open: a stretch, two blinks. */
    EYES_SCENE_WAKE_GRUMPY, /**< ... of a sour or tired face: one eye first, then the other. */
    EYES_SCENE_WAKE_START,  /**< ... of a device moved roughly: wide open at once. */
    EYES_SCENE_ACKNOWLEDGE,
    EYES_SCENE_GOODBYE,
    EYES_SCENE_REFUSE,
    EYES_SCENE_LISTEN_NOD,
    EYES_SCENE_YIELD,    /**< « Go on »: a touch cut a conversation in, the eyes give the floor. */
    EYES_SCENE_SIDE_EYE, /**< A look askance, held: a sour face's answer to a poke. */
    /* The beats of a conversation. All but the first are a motion over the face of the state,
     * which stays the state's. */
    EYES_SCENE_HAND_OVER,     /**< « Over to you »: the assistant has finished; the eyes lean in. */
    EYES_SCENE_LOOKUP_DONE,   /**< A lookup came back done: a little hop. */
    EYES_SCENE_LOOKUP_READY,  /**< A lookup came back with something prepared, awaiting a word:
                                   a nod. */
    EYES_SCENE_LOOKUP_FAILED, /**< A lookup came back failed: a short shake of the head. */
    EYES_SCENE_BLINK,         /**< A blink, as at any boundary of attention, and nothing more. */
    EYES_SCENE_LISTEN_TILT,   /**< Listening: the head tilted to a side for a moment. */
    EYES_SCENE_FLICKED,       /**< Knocked aside by a flick, and shaking it off. */
    EYES_SCENE_CUDDLE,        /**< A finger that stays: eyes shut on a smile, purring. */
    EYES_SCENE_PHEW,          /**< At rest again after a fall: still wide, then a long breath. */
    EYES_SCENE_PLAY_DEAD,     /**< ... or shaken on and on: crosses for eyes, then one eye opens
                                   to see whether anyone is looking. A gag: at rest only. */
    EYES_SCENE_HELLO,         /**< The first visit of a day: « oh! », a glad hop, a wink. */
    EYES_SCENE_REUNION,       /**< Back after days away, to a glad face: joy, and hearts. */
    EYES_SCENE_HUFF,          /**< ... to one that missed them: it looks away, then gives in. */
    EYES_SCENE_GOOD_NIGHT,    /**< The night begins: a yawn, a last look, the eyes close on it. */
    /* Gags, as playing dead is: at rest only (react.c). */
    EYES_SCENE_BIG_TAKE,      /**< The big take: a wind-up, out of its skin, two pinpoints. */
    EYES_SCENE_WOLF,          /**< The wolf at a cabaret: the eyes leap, hearts pound, « who, me? ». */
    EYES_SCENE_STARS,         /**< A knock too many: flattened, dazed, stars going round. */
    EYES_SCENE_AGONY,         /**< The battery's: a bulb going, a last gasp, dead; one eye opens. */
    EYES_SCENE_COUNT,
} eyes_scene_id_t;

/** Every tunable of the face. eyes_config_default() fills it from config/constants.h. */
typedef struct {
    int screen_w;
    int screen_h;
    float spacing_px;
    float center_y_px;
    float half_width_px;
    float half_height_px;
    float gaze_range_x_px;
    float gaze_range_y_px;
    float gaze_perspective;
    float gaze_lid_follow;
    float gaze_open_follow;
    float gaze_home_percent;
    float finger_gain;
    float finger_linger_ms;  /**< The gaze stays where a finger was this long after it lifts. */
    float touch_margin_px;
    float safe_margin_px;
    float render_quantum_px;
    float edge_softness_px; /**< Pixels over which an edge fades; 1 is a crisp edge. */
    float fillet_px;        /**< Radius that rounds the corners the lids make. */
    float lid_arch;         /**< How much a lowered upper lid arches: share of what it hides. */
    eyes_spring_params_t shape_spring;
    eyes_spring_params_t gaze_spring;
    eyes_spring_params_t gaze_slow_spring;
    eyes_spring_params_t lid_spring;
    eyes_spring_params_t motion_spring;
    eyes_spring_params_t snap_spring; /**< The shape in a step of a gag that snaps to its face... */
    eyes_spring_params_t ooze_spring; /**< ... and in one that takes seconds to get there. */
    float second_eye_lag_ms; /**< In a change of face, how long one eye trails the other. */
    float squash_gain;       /**< A fast move of the gaze draws the eyes out along it... */
    float squash_max;        /**< ... by this much at most, their area kept. */
    float motion_squash_height;
    float motion_squash_width;
    eyes_spring_params_t jelly_spring; /**< An eye's shape wobbles on it after a blow... */
    float jelly_landing;     /**< ... of this much per pixel a second when it lands, */
    float jelly_poke;        /**< of this much under a finger, */
    float jelly_blink_pop;   /**< and of this much as it reopens after a blink. */
    float gaze_lead_ms;      /**< In a look to a side the other eye trails by this long... */
    float gaze_lead_max_px;  /**< ... and by this far at most. */
    float gaze_lid_lag_ms;   /**< The lids follow the gaze this long after the eye. */
    float depth_spread;      /**< Eyes that grow part, by this share of their change of width. */
    float glance_min;        /**< A look of the face's own at least this wide... */
    float glance_wind_up;    /**< ... first goes this share of the way backwards... */
    float glance_wind_up_ms; /**< ... for this long, */
    float glance_arc;        /**< then dips on its way by this share of the way across... */
    float glance_arc_ms;     /**< ... over this long. */
    float offstage_reach;    /**< A look that takes the eyes off the screen goes this many times
                                  further than a look on it. */
    float blink_min_ms;
    float blink_max_ms;
    float blink_close_ms;
    float blink_hold_ms;
    float blink_open_ms;
    float blink_offset_min_ms;
    float blink_offset_max_ms;
    float blink_double_percent;
    float blink_double_gap_min_ms;
    float blink_double_gap_max_ms;
    float blink_partial_percent;
    float blink_partial_depth;
    float blink_squash;
    float blink_line_px; /**< Thickness of the line a closed eye leaves. */
    float blink_meet;    /**< Where the lids meet, as a share of the eye's height from its top. */
    float blink_bend;    /**< How much that line hangs, in half heights at rest. */
    float blink_saccade_jump;
    float blink_face_change;        /**< A change of face this large comes with a blink... */
    float blink_face_change_min_ms; /**< ... if the last blink is this old. */
    float saccade_min_ms;
    float saccade_max_ms;
    float micro_saccade_min_ms;
    float micro_saccade_max_ms;
    float micro_saccade_reach;
    float idle_scene_min_ms; /**< A negative value plays no scene at rest. */
    float idle_scene_max_ms;
    float scene_encore_percent; /**< Scenes of rest followed, a moment later, by a second... */
    float scene_encore_min_ms;  /**< ... between these two delays. */
    float scene_encore_max_ms;
    float scene_tempo_min;      /**< A scene of rest is played between this share... */
    float scene_tempo_max;      /**< ... and this share of its written time, drawn each time, */
    float scene_reach_min;      /**< and its looks go between this share ... */
    float scene_reach_max;      /**< ... and this share of their written way. */
    float sleep_after_ms;    /**< A negative value never sleeps on its own. */
    float drowsy_ms;
    float drowsy_blink_slowness;
    float drowsy_blink_rate;
    float breath_period_ms;        /**< A breath at rest (a conversation holds its breath). */
    float breath_variation;        /**< Each breath lasts up to this share more, or less... */
    float breath_depth_variation;  /**< ... and goes this share deeper, or shallower. */
    float breath_inhale_share;     /**< Share of a breath spent breathing in (the quicker part). */
    float breath_amplitude_px;
    float breath_scale;            /**< How much taller a breath makes the eyes... */
    float breath_width_share;      /**< ... and this share of it wider. */
    float sleep_breath_period_ms;
    float sleep_breath_amplitude_px;
    float drift_range_px;
    float drift_period_x_s;
    float drift_period_y_s;
    float tilt_adapt_ms;      /**< A posture that lasts becomes the rest in about this time. */
    float marble_roll_full_g; /**< Felt beyond the rest by this much (in g), the eyes roll as
                                   far as the screen lets them. */
    float marble_fling;       /**< How hard a twirl flings them outwards (1: as physics says). */
    float gravity_floor_px;   /**< Turned a quarter or more, the low eye rests this far from the
                                   low edge. */
    float upside_down_from_g; /**< The eyes fall to the top edge from this much of gravity
                                   towards it (in g), and not before: but for a scene, the one
                                   thing that takes them from their height. */
    float gravity_squeeze_px; /**< Turned on a side, the eye above comes this much closer to the
                                   other... */
    float gravity_min_space_px; /**< ... but no closer than this dark space between them. */
    float gravity_fall_px_s2;   /**< How fast an eye falls faster, in pixels per second per
                                     second. */
    float gravity_bounce;       /**< Share of its speed an eye keeps when it lands, going back
                                     up. */
    eyes_spring_params_t gravity_spring; /**< How an eye goes back up to its place. */
    float tap_memory_ms;
    int taps_to_annoy;
    int taps_to_anger;
    int strokes_to_love;
    float dizzy_ms;
    float sound_attack_ms;
    float sound_release_ms;
    float speak_open_gain;
    float hear_open_gain;
    float speak_smile_gain;
    float speak_bob_px;  /**< How far the voice lifts the whole face while speaking. */
    float speak_beat_px; /**< How far an accent of the voice lifts it for an instant. */
    float phrase_ms;    /**< Speech this long, then a pause, ends a phrase: a blink. */
    float emphasis_level;
    float emphasis_gain;
    float emphasis_every_ms;
    float emphasis_fade_ms;
    float listen_level;
    float listen_nod_min_ms;
    float listen_nod_max_ms;
    eyes_mood_t mood_rest;      /**< Where the mood leans back to... */
    eyes_mood_t mood_settle_ms; /**< ... and in how long, axis by axis. */
    float mood_day_swing;       /**< Share of the day's curve that moves the arousal's rest. */
    float mood_bond_swing;      /**< How far the bond moves the pleasure's rest, at its warmest. */
    /** The baked shapes of the gags; NULL plays the gags without their shapes. */
    const eyes_sprites_t *sprites;
    /** The visible area is the disc inscribed in the screen's square (the 1.75C): the stage keeps
     *  the eyes in it, and they fall onto its arc. */
    bool screen_round;
    /** The device's light (the listening dot) is at the top of the screen, in its middle, not in
     *  its top right corner: the face that looks at it looks up. */
    bool light_on_top;
} eyes_config_t;

/** What the face is doing right now, for logs, tests and the simulator. */
typedef struct {
    eyes_state_t state;
    int rest_scene;       /**< The scene playing at rest, or EYES_SCENE_NONE. */
    int reaction_scene;   /**< The reaction playing, or EYES_SCENE_NONE. */
    uint8_t expression;   /**< The eyes_expr_id_t the eyes are moving to. */
    uint8_t sprite;       /**< The eyes_sprite_kind_t on screen, or EYES_SPRITE_NONE. */
    bool blinking[EYES_COUNT];
    bool drowsy;
    bool asleep;
    bool offstage;        /**< A scene took the eyes off the screen, or they are on their way back:
                               the only time an eye may not be wholly on it. */
    float look_x;         /**< Where the eyes look, -1..1 (further while off the screen). */
    float look_y;
    float drift_x;        /**< Screen-protection offset of the whole face, in pixels. */
    float drift_y;
} eyes_status_t;

/* --- Private state. The caller allocates it; only eyes_core reads or writes its fields. --- */

typedef struct {
    eyes_spring_t sx;
    eyes_spring_t sy;
    eyes_spring_t radius;
    eyes_spring_t dy;
    eyes_spring_t bend;
    eyes_spring_t lid_top;
    eyes_spring_t tilt;
    eyes_spring_t lid_bottom;
    eyes_spring_t curve;
} eyes_channels_t;

typedef struct {
    int16_t scene;  /* a scene, or EYES_SCENE_NONE: the one asked for, as the status says it */
    int16_t played; /* the scene whose steps are played: `scene`, or its variant for this screen */
    uint8_t step;
    bool loop;
    bool mirror;    /* played with left and right swapped */
    float step_ms;  /* time spent in the current step */
    float tempo;    /* this performance: its steps last this share of their written time ... */
    float reach;    /* ... and its looks go this share of their written way */
} eyes_script_t;

typedef struct {
    bool pending;   /* starts once delay_ms has elapsed */
    bool active;    /* the lid is moving, or held closed */
    float delay_ms;
    float t_ms;     /* time since the lid started to move */
    float hold_ms;  /* time kept closed */
    float slowness; /* 1 for a normal blink; above, a slow one */
    float depth;    /* 1 closes the eye; below, a blink that stops short */
} eyes_blink_t;

/* This frame's step of each kind of spring, worked out once for all the springs of a kind. */
typedef struct {
    eyes_spring_gain_t shape;
    eyes_spring_gain_t lid;
    eyes_spring_gain_t gaze;
    eyes_spring_gain_t gaze_slow;
    eyes_spring_gain_t motion;
    eyes_spring_gain_t gravity;
    eyes_spring_gain_t snap;
    eyes_spring_gain_t ooze;
} eyes_gains_t;

/** How many kinds of spring a face has: the members of eyes_gains_t. */
#define EYES_SPRING_KINDS 8

/** How many followers' times are kept at once (eyes_follow): ten are in use, and one more than
 *  are kept would work its share out at every frame (a test holds the count). */
#define EYES_KEPT_FOLLOWS 12

/* A follower's share of a step, for its time. */
typedef struct {
    float time_ms;
    float share;
} eyes_kept_follow_t;

/* What depends on the time between two frames and on a setting alone, kept from one frame to the
 * next for as long as both stay the same (eyes.c, mood.c): the step of each kind of spring, of
 * the eye that trails and of the mood, and the share of every follower (eyes_follow: the sound's
 * envelopes, the posture's rest, the lids' lag, the bands kept clear), one for each time in use.
 * On a display that keeps its rate, none of it asks the mathematics library anything most
 * frames. */
typedef struct {
    uint32_t dt_us;                  /* the step the springs' gains are for; 0: none yet */
    eyes_spring_params_t springs[EYES_SPRING_KINDS]; /* the settings they came from, in
                                                        eyes_gains_t's order */
    float lag_ms;                    /* ... and the trailing eye's */
    eyes_gains_t gains;
    float trailing;                  /* the share the eye that trails hears of each frame */
    float mood_dt_ms;                /* the step the mood's shares are for; 0: none yet */
    eyes_mood_t mood_settle_ms;      /* the settling times they came from */
    eyes_mood_t mood_keeps;          /* the share of its way to its rest each axis keeps */
    uint32_t worked_out;             /* times any of the above was worked out; it wraps */
    float follow_dt_ms;              /* the step the followers' shares are for */
    uint8_t follow_count;            /* how many times are kept */
    uint8_t follow_next;             /* the one a new time takes once all are taken */
    eyes_kept_follow_t follow[EYES_KEPT_FOLLOWS];
    uint32_t follows_worked_out;     /* times a follower's share was worked out; it wraps */
} eyes_kept_steps_t;

typedef struct eyes {
    eyes_config_t cfg;
    uint32_t rng;
    eyes_state_t state;
    eyes_inputs_t inputs;
    bool gravity_known;
    float gravity_rest_x; /* the rest the eyes roll from: the posture kept still, upright or */
    float gravity_rest_y; /* lying flat */
    float gravity_calm_x; /* what is felt, smoothed: how still the device is */
    float gravity_calm_y;
    float still_ms;       /* how long the device has been still, capped */

    /* Animated values. */
    eyes_channels_t channels[EYES_COUNT];
    eyes_spring_t look_x;
    eyes_spring_t look_y;
    eyes_spring_t offset_x; /* pixels a scripted motion adds to both eyes */
    eyes_spring_t offset_y;
    eyes_spring_t squash;   /* how much a scripted motion flattens the eyes, -1..1 */
    eyes_spring_t merge;
    eyes_spring_t drop_x[EYES_COUNT]; /* pixels gravity moves each eye by, and how fast */
    eyes_spring_t drop_y[EYES_COUNT];
    eyes_spring_t sprite_scale;
    float mic_envelope;
    float voice_envelope;
    float emphasis_age_ms; /* time since a loud moment of speech lifted the eyes, capped */
    float speech_run_ms;   /* how long the voice has gone on without a pause, capped */
    float breath_phase;  /* phases are shares of a cycle, kept in [0, 1) */
    float breath_length_ms; /* the breath under way: its length and depth, drawn as it begins */
    float breath_depth;
    uint32_t breath_rng;    /* breathing draws apart: it never changes the film of the rest */
    float breath_reach_px;
    float breath_share; /* how much of a breath is shown: all of it, none in a conversation */
    float drift_phase_x;
    float drift_phase_y;
    float sprite_phase;

    /* Gaze. */
    float wander_x;
    float wander_y;
    float saccade_in_ms;
    float micro_x;
    float micro_y;
    float micro_in_ms;
    float event_look_x;
    float event_look_y;
    float finger_look_x; /* where the gaze was on the finger it last followed ... */
    float finger_look_y;
    float linger_ms;     /* ... and how long it still stays there, the finger gone */

    /* Scripted motion. */
    uint8_t motion;
    float motion_ms;     /* place in the motion's cycle */

    /* Blinks. */
    eyes_blink_t blink[EYES_COUNT];
    float blink_in_ms;
    float blink_gap_ms;
    bool blink_again;
    float since_blink_ms;

    /* Scenes. */
    eyes_script_t rest;
    eyes_script_t reaction;
    eyes_script_t state_loop;
    float idle_scene_in_ms;
    /* For each scene of rest, how many others have played since it did, up to
     * EYES_SCENE_MEMORY: the longer ago, the likelier it is to be the next. */
    uint8_t since_played[EYES_SCENE_IDLE_COUNT];
    bool second_beat; /* the scene of rest that comes next is the second of its phrase */
    float listen_nod_in_ms;
    uint8_t listen_beat; /* the last way it showed it follows what is said: the next is another */

    /* Sleep. */
    float rest_ms;
    bool drowsy;
    bool asleep;
    bool face_down;

    /* Character. */
    eyes_mood_t mood;
    float hour;        /* the local hour, 0..24; negative: nobody knows it */
    float bond;        /* how warm the face is to the person, -1..1; 0: it knows nobody */
    uint8_t rest_face; /* the expression the mood gives the face at rest */
    uint8_t owed;      /* what was said to sleeping eyes (who comes, a battery running low) and is
                          answered once they are awake: its stimulus plus one; 0: nothing */
    /* What repeats, for each thing that happens to the face: how many times in a row, how long
     * ago, and the scene that last answered it. */
    uint8_t seen[EYES_STIMULUS_SLOTS];
    float seen_age_ms[EYES_STIMULUS_SLOTS];
    int8_t answered[EYES_STIMULUS_SLOTS];

    /* Acting. */
    eyes_spring_t jelly[EYES_COUNT]; /* how far a blow has an eye off its shape: above zero
                                        flattened (wider, shorter), below it drawn out */
    eyes_spring_t depth; /* how near the face is, 1 at rest: its eyes part as it comes nearer */
    float trail_x;       /* where the eye that trails in a look to a side is looking */
    float lid_look_y;    /* the gaze the lids have caught up with */
    bool glance_on;      /* a look of the face's own is being acted: from where the gaze */
    float glance_from_x; /* rested... */
    float glance_from_y;
    float glance_ms;     /* ... since this long */

    /* The stage (stage.c): where the eyes may be. */
    float occupied_top;    /* rows at the top and at the bottom something else occupies, as */
    float occupied_bottom; /* asked ... */
    float kept_top;        /* ... and as kept out of now (a band that comes pushes the eyes out */
    float kept_bottom;     /* in a moment, not at once) */
    float offstage_px;     /* how far past the screen's sides the eyes are let now: all the way
                              while a scene takes them off it, closing once it no longer does */
    float offstage_top_px;    /* the same past its top and past its bottom: open only where */
    float offstage_bottom_px; /* nothing is, closing as soon as something comes there */

    eyes_kept_steps_t kept; /* the steps kept from the last frame */

    /* What is shown. */
    uint8_t expression;
    uint8_t driven_expression; /* the expression the springs were last sent to */
    bool driven_mirror;
    uint8_t late_eye;          /* the eye that trails the other in the current change of face */
    uint8_t sprite_kind;
    eyes_pose_t pose_next;
    eyes_pose_t pose_presented;
    eyes_pose_t pose_built;  /* the pose frame_next was built from */
    eyes_frame_t frame_next; /* the outlines of the eyes, built when a frame is first drawn */
    bool frame_ready;        /* frame_next is pose_next's */
    uint32_t outlines_built; /* eyes worked out so far, for the logs and the tests */
    eyes_sprite_instance_t sprites_next[EYES_MAX_SPRITES];
    eyes_sprite_instance_t sprites_presented[EYES_MAX_SPRITES];
} eyes_t;

/* --- API ----------------------------------------------------------------------------------- */

/** @brief Fill a configuration with the values of config/constants.h for a screen size. */
void eyes_config_default(eyes_config_t *cfg, int screen_w, int screen_h);

/**
 * @brief Start a face: closed eyes that open, at rest.
 *
 * @param eyes The face, memory owned by the caller.
 * @param cfg Its configuration; copied.
 * @param seed Seed of everything random; the same seed and inputs play the same film.
 */
void eyes_init(eyes_t *eyes, const eyes_config_t *cfg, uint32_t seed);

/**
 * @brief The face's own copy of its configuration, for a tool that tunes it while it runs.
 *
 * A value changed here is read from the next frame on.
 */
eyes_config_t *eyes_tunables(eyes_t *eyes);

/** @brief Say what the companion is doing. Leaving EYES_IDLE cancels the scene played at rest. */
void eyes_set_state(eyes_t *eyes, eyes_state_t state);

/**
 * @brief Say what just happened; starts the matching reaction.
 *
 * Eyes that dozed off at rest wake up instead of reacting. Eyes asked to sleep (EYES_SLEEP) or
 * lying face down stay asleep.
 */
void eyes_post_event(eyes_t *eyes, const eyes_event_t *event);

/** @brief Give this frame's sensed values. They are kept until the next call. */
void eyes_feed(eyes_t *eyes, const eyes_inputs_t *inputs);

/** @brief Play a scene now, as a reaction. For previews and tests; an unknown scene is ignored. */
void eyes_play_scene(eyes_t *eyes, eyes_scene_id_t scene);

/**
 * @brief A scene's name ("yawn", "look_around"), for the logs, the tools and the tests. No scene,
 * or an unknown one, is "none"; never NULL.
 */
const char *eyes_scene_name(int scene);

/** @brief The face's mood right now. */
void eyes_get_mood(const eyes_t *eyes, eyes_mood_t *out);

/**
 * @brief Give the face a mood: the one kept through a restart, or one a tool sets.
 *
 * Each axis is brought into its range; one that is no finite number takes its rest. NULL
 * changes nothing.
 */
void eyes_set_mood(eyes_t *eyes, const eyes_mood_t *mood);

/**
 * @brief Say what time it is, as a local hour from 0 to 24: the day moves how lively the face
 * is at rest. Any other value (a clock nobody has set): the hour is not known, and moves nothing.
 */
void eyes_set_hour(eyes_t *eyes, float hour);

/**
 * @brief Say how warm the face is to the person, -1 to 1: 0 for someone it does not know, 1 for
 * someone it knows well who is about, below 0 for someone it knows and misses. It moves where
 * the pleasure leans back to at rest (a face that knows its person is gladder, one left alone
 * for days sourer), and opens the scenes of rest it keeps for someone it knows. Anything that is
 * no finite number: 0.
 */
void eyes_set_bond(eyes_t *eyes, float warmth);

/**
 * @brief Say what else is on the screen: the eyes keep out of its top `top_px` rows and of its
 * bottom `bottom_px` rows, whatever moves them (a line of text or the listening dot is drawn
 * « the lighter wins »: an eye over it would erase it). A band that comes pushes the eyes out in
 * a moment, without a jump. Zero, a negative value or one that is no number: nothing there; a
 * band is never more than a third of the screen.
 */
void eyes_set_occupied(eyes_t *eyes, float top_px, float bottom_px);

/**
 * @brief Advance the face by the time elapsed since the last call, in microseconds.
 *
 * Any step is safe; one longer than a second (a stalled clock) is played as a second.
 */
void eyes_update(eyes_t *eyes, uint32_t dt_us);

/**
 * @brief The rectangles that differ between what is on screen and the frame to draw.
 *
 * Even coordinates and sizes, inside the screen. Zero means nothing moved: nothing to send.
 *
 * @param[out] out Room for EYES_MAX_FRAME_RECTS rectangles.
 * @return How many were written.
 */
int eyes_dirty_rects(const eyes_t *eyes, eyes_rect_t out[EYES_MAX_FRAME_RECTS]);

/**
 * @brief How far what is on screen is from the frame to draw, in pixels: the largest move of an
 * edge of an eye or of a shape since eyes_presented().
 *
 * A caller may let a change too small to see wait (and call eyes_presented() only once it has
 * sent it): whenever eyes_dirty_rects() returns a rectangle, this is above zero.
 */
float eyes_pending_px(const eyes_t *eyes);

/**
 * @brief Prepare the frame to draw: work out the eyes that changed since the last one drawn.
 *
 * Optional: the first band an eye reaches does it otherwise. A frame nobody draws costs nothing.
 */
void eyes_prepare(eyes_t *eyes);

/**
 * @brief Render the frame to draw into one band of coverage (0 black .. 255 lit).
 *
 * A band no eye reaches works no outline out (it shows the shapes of a gag at most): another
 * layer redrawn beside the eyes costs none of their work.
 */
void eyes_render_band(eyes_t *eyes, const eyes_rect_t *band, uint8_t *coverage, int stride);

/**
 * @brief How many eyes were worked out since the start: what drawing asked of the engine, the
 * largest share of a frame's time. For the logs, the simulator and the tests; it wraps.
 */
uint32_t eyes_outlines_built(const eyes_t *eyes);

/**
 * @brief How many times the steps of what moves at a pace of its own (the springs, the eye that
 * trails, the mood) were worked out since the start: once whenever the time between two frames
 * or one of their settings changes, never on a frame like the last. For the logs and the tests;
 * it wraps.
 */
uint32_t eyes_steps_worked_out(const eyes_t *eyes);

/**
 * @brief How many times a follower's share of a step was worked out since the start: once for
 * each time in use whenever the time between two frames changes, never on a frame like the last.
 * For the logs and the tests; it wraps.
 */
uint32_t eyes_follows_worked_out(const eyes_t *eyes);

/** @brief Say the frame was sent: it becomes what is on screen. */
void eyes_presented(eyes_t *eyes);

/** @brief What the face is doing right now. */
void eyes_get_status(const eyes_t *eyes, eyes_status_t *out);

/** @brief The geometry of the frame to draw. */
const eyes_pose_t *eyes_pose(const eyes_t *eyes);

/**
 * @brief The shapes of the frame to draw, as eyes_render_band() draws them: EYES_MAX_SPRITES
 *        places, a kind of EYES_SPRITE_NONE for an empty one.
 */
const eyes_sprite_instance_t *eyes_shapes(const eyes_t *eyes);

/** @brief Which part of the face a screen position is on; follows the eyes as they move. */
eyes_zone_t eyes_zone_at(const eyes_t *eyes, float x, float y);

#ifdef __cplusplus
}
#endif
