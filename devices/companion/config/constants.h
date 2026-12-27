/*
 * LIA companion - every tunable constant of the firmware, in one file.
 *
 * Settings that belong to a person or an installation (Wi-Fi, the LIA address and key) live in
 * user_config.h. Pins belong to the board (its profile, components/board/boards/).
 * Everything else is here, grouped by subsystem; each value says its unit.
 *
 * The face's repertoire - what each expression looks like, what each scene plays - is not a
 * setting: it is in components/eyes_core/src/expr_table.c and scenes.c.
 */
#pragma once

/* ---------------------------------------------------------------------------------------------
 * Display
 * ------------------------------------------------------------------------------------------- */

/**
 * What one transfer to the panel holds, in pixels: sixteen full lines of the 1.8's 368. A band is
 * rendered into an internal buffer, then sent; a wider screen gets fewer lines of as many pixels
 * (the internal memory it takes is the same on every board), a narrow rectangle taller bands.
 */
#define DISPLAY_BAND_PIXELS (368 * 16)

/**
 * Brightness, as a percentage of the panel's maximum: while the companion listens; at rest, its
 * eyes open; while they sleep (closed eyes hardly move, so they are kept dim). None goes above
 * the person's ceiling (COMPANION_BRIGHTNESS_CEILING_PERCENT, config/user_config.h).
 */
#define DISPLAY_BRIGHTNESS_ACTIVE_PERCENT 70
#define DISPLAY_BRIGHTNESS_REST_PERCENT 50
#define DISPLAY_BRIGHTNESS_ASLEEP_PERCENT 12
/** The person's level (the light bar of the status card, kept by the device): the level while
 *  the companion listens, the first above until they set one. Rest, sleep and what the mood
 *  moves keep their share of it (display_out/brightness.h). The bar goes down to this and no
 *  lower, so that the card that sets it can always be read, and up to the person's ceiling. */
#define DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT 10
/** At rest the light follows the face, by the panel's level alone (nothing is drawn for it): a
 *  glad face glows this much more at the most, a sour or a tired one this much less; a startled
 *  or surprised one lights up by the lift for as long as it is. The owner's choice among the
 *  effects that cost nothing (2026-12-18); the amounts are written before a day of use. */
#define DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT 8
#define DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT 12
/** The face's ink, each colour a share of the panel's full (frame_plan_ink_t): a bluish white,
 *  the owner's choice (2026-12-18, among white, light grey, bluish and warm white, on the
 *  simulator's own image) so that the highlight below shows. Blue stays at its full: the
 *  colour that wears first on an AMOLED works no more than for the white it replaces. */
#define DISPLAY_INK_RED 0.80f
#define DISPLAY_INK_GREEN 0.87f
#define DISPLAY_INK_BLUE 1.0f
/** The hearts (display_out/layer_colour.h): red (frame_plan_ink_t), each with a small highlight
 *  on its right lobe, as the owner asked (2026-12-18): its centre this share of the mask's side
 *  right of the heart's centre and this share above it, turned and grown with the heart; its
 *  radius this share of the mask's side. */
#define DISPLAY_HEART_RED 1.0f
#define DISPLAY_HEART_GREEN 0.13f
#define DISPLAY_HEART_BLUE 0.20f
#define DISPLAY_HEART_GLINT_ACROSS 0.27f
#define DISPLAY_HEART_GLINT_UP 0.27f
#define DISPLAY_HEART_GLINT_RADIUS 0.055f
/** The eyes' highlight (display_out/layer_colour.h): a disc of the panel's white on the column
 *  this share of the eye's half width right of its centre, this share of the lit height below
 *  the lit top (a lid takes it down), its radius this share of the smaller of the half width and
 *  the lit half height; none under this radius (a closed eye's line, a hidden eye). */
#define DISPLAY_GLINT_ACROSS 0.46f
#define DISPLAY_GLINT_DOWN 0.24f
#define DISPLAY_GLINT_RADIUS 0.18f
#define DISPLAY_GLINT_MIN_RADIUS_PX 2.0f
/** How much the brightness may change from one frame to the next: it fades, never jumps. The
 *  status card goes through dark faster, to come and go in a fraction of a second. */
#define DISPLAY_BRIGHTNESS_STEP_PERCENT 1
#define DISPLAY_BRIGHTNESS_FAST_STEP_PERCENT 7

/** Frames per second. The face moves the same at any rate; this is how often it is redrawn. */
#define DISPLAY_FRAME_RATE_HZ 60
/** The rate while the drawing's core is short of time (display_out/cadence.h). The drawing shares
 *  it with the voice's encoder; the two together once left its idle task no time until the
 *  watchdog restarted the device (17/12). Under DISPLAY_CADENCE_SLOW_BELOW of the core left idle
 *  for DISPLAY_CADENCE_SLOW_AFTER_MS in a row, the face slows down; it goes back once the full
 *  rate would leave DISPLAY_CADENCE_FULL_ABOVE, not before DISPLAY_CADENCE_SLOW_AT_LEAST_MS. The
 *  shares are read over DISPLAY_CADENCE_WINDOW_MS. Measured in a conversation (17/12): the
 *  drawing 43 % of the core, the encoder 33 % (46-50 % on a voice without a pause), 22 % left.
 *  The wait is the owner's decision of 2026-12-18: in seven conversations every fall to the slow
 *  rate had come from ONE window where a change of face made the drawing take 36-46 % of the
 *  core, never from a shortage that lasted; the watchdog itself waits eight seconds
 *  (CONFIG_ESP_TASK_WDT_TIMEOUT_S). */
#define DISPLAY_SLOW_FRAME_RATE_HZ 30
#define DISPLAY_CADENCE_SLOW_BELOW 0.15f
#define DISPLAY_CADENCE_SLOW_AFTER_MS 1000
#define DISPLAY_CADENCE_FULL_ABOVE 0.20f
#define DISPLAY_CADENCE_SLOW_AT_LEAST_MS 3000
#define DISPLAY_CADENCE_WINDOW_MS 500
/** A frame that comes within this of a whole number of periods after the last gives the face
 *  that whole step (cadence_step_us): the drawing task is woken on the millisecond, so its frames
 *  come 16 or 17 ms apart for a period of 16.67, and a face given the time measured would work
 *  its springs' steps out anew at every frame (measured 2026-12-22: 24 calls into the
 *  mathematics library a frame, 50 µs). */
#define DISPLAY_CADENCE_STEP_SLACK_US 1000

/**
 * The panel's scan (display_out/scan_clock.h). The panel redraws itself from its own memory, row
 * after row, and says when a scan ends: its tearing signal, on a pin of both boards (their
 * schematics: LCD_TE). A frame is sent once the scan has left the lowest of its rows, so that no
 * eye is shown half new and half old (the owner saw them torn on fast sideways motion,
 * 2026-12-22).
 *
 * A signal is a scan's when its redraw lasts within DISPLAY_SCAN_PERIOD_TOLERANCE of the frames'
 * own period and its short level no more than DISPLAY_SCAN_BLANK_MAX_SHARE of it; it is trusted
 * after DISPLAY_SCAN_LOCK_AFTER redraws in a row on the beat, and no longer after
 * DISPLAY_SCAN_LOST_AFTER off it or silent. An instant counts when it comes within
 * DISPLAY_SCAN_LATE_US of its beat (an interrupt served late stamps it late). The redraw's length
 * given out to the face's steps follows the panel's only once it has moved by
 * DISPLAY_SCAN_STEADY_US: the face keeps what it worked out for a step (cadence.h).
 * DISPLAY_SCAN_GUARD_ROWS are kept between the scan and the rows a frame writes: what the
 * instants and the waits are not sure of (a row lasts some 36 µs).
 */
#define DISPLAY_SCAN_PERIOD_TOLERANCE 0.10f
#define DISPLAY_SCAN_BLANK_MAX_SHARE 0.25f
#define DISPLAY_SCAN_LOCK_AFTER 8
#define DISPLAY_SCAN_LOST_AFTER 12
#define DISPLAY_SCAN_LATE_US 400
#define DISPLAY_SCAN_STEADY_US 8
#define DISPLAY_SCAN_GUARD_ROWS 12
/** The edges of the tearing signal kept between two frames (board.h,
 *  board_display_sync_take()): two a redraw, so four frames' worth at the slow rate. A line
 *  whose edges come faster than a panel's is not one's and is left alone (board/sync_watch.h):
 *  a store's worth of them or more, at more than a store's worth in BOARD_SYNC_FULL_WITHIN_MS
 *  (160 redraws a second: no panel), BOARD_SYNC_FULL_TAKES_MAX takes in a row. A store found
 *  full because the drawing task was held up says nothing against the panel. */
#define BOARD_SYNC_EDGES_KEPT 16
#define BOARD_SYNC_FULL_WITHIN_MS 50
#define BOARD_SYNC_FULL_TAKES_MAX 8
/** The drawing task by the panel's scan (display_out/port). A frame starts early enough for what
 *  comes before its sending (what was said, the eyes moved, their outlines) to be done as the
 *  scan leaves its rows: by the longest that took of late, which eases by a
 *  DISPLAY_SCAN_LEAD_EASES-th a frame, and DISPLAY_SCAN_LEAD_MARGIN_US more (the task is woken on
 *  the millisecond). It then sleeps to the instant itself, woken by a timer; a wait shorter than
 *  DISPLAY_SCAN_WAIT_MIN_US is not worth a wake-up. A frame ready late still goes at once when
 *  its sending fits before the scan is back: what a pixel takes to draw and send is followed
 *  from the frames sent (DISPLAY_SCAN_SEND_US_PER_1024_PX before the first; measured 2026-12-22:
 *  205), with DISPLAY_SCAN_SEND_MARGIN_US for the last band on its way. A panel that gives no
 *  signal DISPLAY_SCAN_ABSENT_AFTER_MS after the start is said once. */
#define DISPLAY_SCAN_LEAD_MARGIN_US 1500
#define DISPLAY_SCAN_LEAD_EASES 32
#define DISPLAY_SCAN_WAIT_MIN_US 60
#define DISPLAY_SCAN_SEND_US_PER_1024_PX 200
#define DISPLAY_SCAN_SEND_MARGIN_US 800
#define DISPLAY_SCAN_ABSENT_AFTER_MS 5000

/**
 * Presenting (display_out/present.h). What is on screen is never this far, in pixels, from the
 * face of the moment, nor older than DISPLAY_PRESENT_HOLD_MAX_MS while a change waits: a change
 * smaller than that waits for the next (breathing and a voice move the eyes a quarter of a pixel
 * a frame, and each frame sent is both eyes drawn and transferred whole), a change one can see
 * goes out at the frame it is made. Half a pixel is 0.04 mm on this panel, across an edge 4.5
 * pixels soft. Measured on the films of tests/host/test_budget.c (2026-12-18, every frame
 * checked against a whole fresh one): a pixel is 58 levels of 255 off at most while a change
 * waits (held there to 64), and the eyes are worked out 34 % less often at rest, 35 % while the
 * person speaks, 14 % while LIA speaks, 4 % during a lookup, whose eyes run along lines without
 * a pause. A hold longer than 100 ms saved nothing more on a replay of the engine.
 *
 * Short of time (under DISPLAY_CADENCE_TIGHT_BELOW of the core left idle, until
 * DISPLAY_CADENCE_EASE_ABOVE is back) the threshold rises to the tight one before the frame
 * rate falls: slow motion pays, fast motion keeps its sixty frames a second. On the same films
 * at 1 px: a quarter less work again while someone speaks, a pixel 108 levels off at most.
 * Measured on the device (2026-12-18, the load probe, docs/technical/COMPANION_QUALITY.md, R13):
 * beside a voice being encoded, tightening gives back 5 points of the core (the drawing 27 % of
 * it, then 21 %), half the gap between the two bounds, so the threshold does not swing; the face
 * kept its sixty frames a second there but for 0 to 4 s in 30, where the face of 2026-12-17 spent
 * 29 s in 30 at the slow rate.
 */
#define DISPLAY_PRESENT_THRESHOLD_PX 0.5f
#define DISPLAY_PRESENT_TIGHT_THRESHOLD_PX 1.0f
#define DISPLAY_PRESENT_HOLD_MAX_MS 100
#define DISPLAY_CADENCE_TIGHT_BELOW 0.30f
#define DISPLAY_CADENCE_EASE_ABOVE 0.40f

/** The eyes keep this far from what else is on the screen (the listening dot, the clock, a
 *  notice: display_out/present.h, present_occupied()): room for an eye's soft edge
 *  (EYES_EDGE_SOFTNESS_PX) and a little dark between the two. */
#define DISPLAY_KEEP_OUT_GAP_PX 8

/** The panel's gamma: a pixel half covered must emit half the light, not half the code. */
#define DISPLAY_GAMMA 2.2f

/** A transfer to the panel that has not ended after this long is counted as failed. */
#define DISPLAY_TRANSFER_TIMEOUT_MS 200

/** States and events waiting for the task that draws; more than this at once are dropped. */
#define DISPLAY_COMMAND_QUEUE_LENGTH 16

/** The task that draws: its stack, its priority, the core it runs on. */
#define DISPLAY_RENDER_TASK_STACK_BYTES 8192
#define DISPLAY_RENDER_TASK_PRIORITY 6
#define DISPLAY_RENDER_TASK_CORE 1

/** How often the figures of the display are written to the log, in milliseconds. */
#define DISPLAY_STATS_PERIOD_MS 60000
/** 1: a measurement build: the face's update is timed section by section (eyes/eyes_profile.h)
 *  and logged by the drawing task every DISPLAY_PROFILE_EVERY_FRAMES frames, with the drawing
 *  task's own parts of « moved ». 0 in use: nothing of it is compiled. */
#define EYES_PROFILE_SECTIONS 0
/** 0: a measurement build: the panel's scan is followed and the frames it crosses are counted
 *  (display_out_stats_t), but each frame is sent as soon as it is ready, as before the scan was
 *  followed: how often frames are torn without the wait. 1 in use. */
#define DISPLAY_SCAN_GATE 1
#define DISPLAY_PROFILE_EVERY_FRAMES 600

/**
 * The panel's corners are rounded: what must stay whole on screen is kept out of a corner of
 * this radius. A bound chosen for any panel of this kind, not a measurement of this one.
 */
#define DISPLAY_SAFE_CORNER_RADIUS_PX 100.0f

/**
 * The listening dot (green: listening, red: not), in the top right corner (at the top, in the
 * middle, on a round screen: display_out/screen_layout.h): its radius; where its centre sits from
 * the top and right edges (from the top alone on a round screen; whole inside the safe corner
 * above); how far it wanders, a new place every minute, never the same twice in a row, so that no
 * pixel is always lit; its slow breath between two dim levels, shares of the full colour; and,
 * red, how long one blink lasts (lit, then dark) while the network is too weak to listen (the
 * owner, 2026-12-26: « le petit point rouge clignote »).
 */
#define DISPLAY_DOT_RADIUS_PX 5.0f
#define DISPLAY_DOT_MARGIN_PX 38
#define DISPLAY_DOT_WANDER_PX 4
#define DISPLAY_DOT_MOVE_MS 60000
#define DISPLAY_DOT_BREATH_MS 4000
#define DISPLAY_DOT_LEVEL_LOW 0.18f
#define DISPLAY_DOT_LEVEL_HIGH 0.40f
#define DISPLAY_DOT_BLINK_MS 1000
/** While listening, how long it has lasted, at the dot's left (display_out/layer_clock.h; the
 *  owner, 17/12: « en écoute active, un petit compteur de durée »): this far from the dot's edge,
 *  this light (0..255 of the white: dim, as the dot), coming and going over this time. It moves
 *  with the dot: it never marks the panel. */
#define DISPLAY_CLOCK_GAP_PX 8
#define DISPLAY_CLOCK_LIGHT 120
#define DISPLAY_CLOCK_FADE_MS 400.0f
/** While nothing is counted, the hour of the day and the date stand in the middle of the top, on
 *  the dot's line (the owner, 23/12: « afficher discrètement la date et l'heure en haut des
 *  écrans », then « l'heure et date sont centrés »): side by side, the hour first, this far
 *  apart; on either side of a dot that sits there (a round screen's). */
#define DISPLAY_CLOCK_DATE_GAP_PX 12

/**
 * Notices (« Écoute activée »): one line under the eyes that fades in, stays, then fades out;
 * its baseline, from the bottom of the screen; the room left free on each side (a longer line
 * is cut and ends with an ellipsis).
 */
#define DISPLAY_NOTICE_FADE_IN_MS 250
#define DISPLAY_NOTICE_HOLD_MS 2000
#define DISPLAY_NOTICE_FADE_OUT_MS 400
/**
 * The picture shown as the device starts (layer_splash.h; the owner, 2026-12-24: « au démarrage,
 * un splashscreen », cut round on the round screen, left square on the other): it fades in,
 * stays, fades out, and the face comes. Short on purpose: a still picture is what marks an
 * AMOLED panel, and the device is no slower to be ready for it (the network is joined meanwhile).
 */
#define DISPLAY_SPLASH_FADE_IN_MS 300
#define DISPLAY_SPLASH_HOLD_MS 1800
#define DISPLAY_SPLASH_FADE_OUT_MS 400
#define DISPLAY_NOTICE_BASELINE_PX 56
#define DISPLAY_NOTICE_MARGIN_PX 28
/** On a round screen the line sits higher, where the disc is wide enough for every notice whole
 *  (tests/host/test_round_screen.c: every text in every language), its margins kept from the
 *  disc's own edge. */
#define DISPLAY_NOTICE_ROUND_BASELINE_PX 76
#define DISPLAY_NOTICE_ROUND_MARGIN_PX 12

/**
 * The status card (PWR, short press): rows of « label  value » in the middle of the screen, in
 * place of the face. How long it stays; from one row's baseline to the next; the space between
 * the labels and the values; the room left free on each side; how much light the labels give
 * next to the values (0..255); how long it waits for the panel to go dark before it comes or
 * goes anyway.
 */
#define DISPLAY_CARD_HOLD_MS 5000
#define DISPLAY_CARD_ROW_PX 34
#define DISPLAY_CARD_GAP_PX 14
#define DISPLAY_CARD_MARGIN_PX 24
#define DISPLAY_CARD_LABEL_LIGHT 150
#define DISPLAY_CARD_DARK_WAIT_MS 600
/**
 * The card's two pages (the owner, 2026-12-23: « clic 1 page state, clic 2 les barres, clic 3
 * écran et de manière cyclique »): PWR shows its rows, PWR again its bars, PWR again the face.
 * Two dots at the bottom say which page is shown: their radius, from one's middle to the
 * other's, and from their middle to the bottom of the screen (under the notice's line, inside
 * the disc of a round one).
 */
#define DISPLAY_CARD_PAGE_DOT_PX 4
#define DISPLAY_CARD_PAGE_DOT_GAP_PX 18
#define DISPLAY_CARD_PAGE_DOT_BOTTOM_PX 36

/**
 * The status card's bars, on the page after its rows: the loudspeaker's volume, the microphone's
 * level (the owner, 2026-12-21: « comme l'utilisateur peut contrôler le volume entrée et le
 * volume sortie indépendamment »), then the panel's light (2026-12-23). Each moves by steps of
 * this much; a bar keeps this margin on each side (of the disc's chord on a round screen) and
 * this space from the next; its track is this tall, its knob this wide (radius); the empty part
 * of the track gives this much light (0..255). A bar is not aimed at: a finger sliding sideways
 * moves the bar nearest where it landed, anywhere above the bars the volume, the bar's length
 * being its whole range (the owner's use, 2026-12-18: fourteen swipes and the card called back
 * three times to go from 75 to 60 %, on a bar that took a finger within 3 mm of its line).
 */
#define DISPLAY_CARD_BAR_STEP 5
#define DISPLAY_CARD_BAR_MARGIN_PX 48
#define DISPLAY_CARD_BAR_GAP_PX 30
#define DISPLAY_CARD_TRACK_PX 14
#define DISPLAY_CARD_KNOB_PX 18
#define DISPLAY_CARD_TRACK_LIGHT 70

/*
 * An AMOLED panel keeps the mark of an image that stays. Nothing static is ever left on
 * screen: the face always moves, the task that draws it is watched (a stall restarts the
 * device), and the panel is lit only once a frame has been drawn.
 */

/* ---------------------------------------------------------------------------------------------
 * Eyes - geometry (pixels, the same on every screen: tuned on the 1.8's 368 x 448, seen on the
 * 1.75C's round 466 x 466 by the owner, 2026-12-21: « ça va c'est propre »)
 * ------------------------------------------------------------------------------------------- */

/** Distance between the centres of the two eyes. */
#define EYES_SPACING_PX 140.0f
/** How far the eyes' centre line rests above the middle of the screen: at 212 on the 1.8's 448,
 *  at 221 on the 1.75C's 466. */
#define EYES_CENTER_ABOVE_MIDDLE_PX 12.0f
/** Half width and half height of an eye at rest: a fifth smaller than the first face, so that the
 *  eyes travel the whole screen (the owner, 17/12: « réduire la taille des yeux doit servir à
 *  améliorer l'usage de tout l'espace de l'écran pour gagner en dynamisme »). */
#define EYES_HALF_WIDTH_PX 44.0f
#define EYES_HALF_HEIGHT_PX 60.0f
/** Corner radius at rest, as a share of the smaller half size (1 = a pill). */
#define EYES_RADIUS_RATIO 0.56f
/** How far the eyes travel when they look fully to a side, or fully up or down (the eyes move,
 *  they have no pupils): to within a few pixels of the screen's sides, from near its top to just
 *  above the notices' line (test_director: the_eyes_travel_the_whole_screen). The first face:
 *  34 and 38. */
#define EYES_GAZE_RANGE_X_PX 56.0f
#define EYES_GAZE_RANGE_Y_PX 84.0f
/** How much bigger the eye on the side of the gaze gets (and the other smaller), at full gaze. */
#define EYES_GAZE_PERSPECTIVE 0.12f
/** Looking down lowers the upper lids by this share of the eye, at full gaze. */
#define EYES_GAZE_LID_FOLLOW 0.22f
/** Looking up makes the eyes this much taller, at full gaze. */
#define EYES_GAZE_OPEN_FOLLOW 0.07f
/** Share of the gaze's jumps that come back to the person in front, in percent. */
#define EYES_GAZE_HOME_PERCENT 35
/** A finger this far from the centre (1 = the edge of the screen) already has the full gaze. */
#define EYES_FINGER_GAIN 1.15f
/** Once the finger lifts the gaze stays where it was for this long, then goes back to its own
 *  looks: eyes that snap away the instant a finger leaves were following a pointer, not a person. */
#define EYES_FINGER_LINGER_MS 450
/** A touch this close to an eye, above, below or on its outer side, is a touch on the eye. */
#define EYES_TOUCH_MARGIN_PX 14.0f
/** Nothing is drawn closer than this to the edge of the screen. */
#define EYES_SAFE_MARGIN_PX 6.0f
/** Motion smaller than this is not redrawn: it would cost a transfer nobody can see. */
#define EYES_RENDER_QUANTUM_PX 0.25f
/** Pixels over which the edge of an eye fades from lit to dark, as a slight blur does (a gentle
 * start and end, not a straight ramp): no cut-out edge. 1 is crisp. On the panel a pixel is
 * 0.08 mm: this is a third of a millimetre. */
#define EYES_EDGE_SOFTNESS_PX 4.5f
/** Radius that rounds every corner a lid makes on an eye: no point, no square corner. */
#define EYES_FILLET_PX 9.0f
/** How much a lowered upper lid arches, its ends lower than its middle, as a share of what it
 * hides. 0: the face's register is squares and rectangles cut straight by their lids, never an
 * almond. */
#define EYES_LID_ARCH 0.0f

/* ---------------------------------------------------------------------------------------------
 * Eyes - motion (springs: frequency in hertz, damping 0 = bouncy .. 1 = no overshoot)
 * ------------------------------------------------------------------------------------------- */

/** Size, roundness and place of an eye: a soft arrival with a hint of a bounce. */
#define EYES_SHAPE_SPRING_HZ 3.0f
#define EYES_SHAPE_SPRING_DAMPING 0.72f
/** The gaze: quick, and it lands without passing its target. */
#define EYES_GAZE_SPRING_HZ 4.0f
#define EYES_GAZE_SPRING_DAMPING 0.88f
/** The gaze when it glides instead of jumping (a daydream, a search). */
#define EYES_GAZE_SLOW_SPRING_HZ 1.5f
#define EYES_GAZE_SLOW_SPRING_DAMPING 1.0f
/** The lids. */
#define EYES_LID_SPRING_HZ 5.0f
#define EYES_LID_SPRING_DAMPING 0.9f
/** What a hop, a nod or a shake goes through: fast enough to follow them, and a motion that
 *  stops while the eyes are away from their place glides back instead of jumping. */
#define EYES_MOTION_SPRING_HZ 8.0f
#define EYES_MOTION_SPRING_DAMPING 0.9f
/** The two other paces a gag may give the shape and the lids: one snaps, fast, past its place, and
 *  rings there (a cartoon's burst); one oozes, seconds on its way (melting). */
#define EYES_SNAP_SPRING_HZ 9.0f
#define EYES_SNAP_SPRING_DAMPING 0.26f
#define EYES_OOZE_SPRING_HZ 0.32f
#define EYES_OOZE_SPRING_DAMPING 1.0f
/** In a change of face one eye, drawn at random, follows the other this long after: two eyes
 * never move as one machine. A few pixels of difference for a tenth of a second at most. */
#define EYES_SECOND_EYE_LAG_MS 30
/** A fast move of the gaze draws the eyes out along it and squeezes them across by as much, their
 *  area kept (the smear an animator draws): this share of the size per (gaze range per second). */
#define EYES_SQUASH_GAIN 0.018f
/** The most it draws an eye out: seen on this screen (a sweep across makes an eye a third wider
 *  for its height), and gone as the eye arrives (test_acting). The first face: 0.05, « too little
 *  to be seen as a deformation ». */
#define EYES_SQUASH_MAX 0.16f
/** How much a scripted motion squashes the eyes at the bottom of a hop: flatter, and wider. A
 *  fifth of the height, so that it is seen on this screen (test_director,
 *  every_motion_reads_on_a_small_screen). */
#define EYES_MOTION_SQUASH_HEIGHT 0.20f
#define EYES_MOTION_SQUASH_WIDTH 0.12f

/* ---------------------------------------------------------------------------------------------
 * Eyes - acting (what makes two rectangles move like something alive; pose arithmetic only)
 * ------------------------------------------------------------------------------------------- */

/** An eye is jelly: a landing, a finger or a blink gives its shape a blow, and it wobbles back,
 *  wider and shorter then narrower and taller, its area kept. About two swings one can see. */
#define EYES_JELLY_SPRING_HZ 7.0f
#define EYES_JELLY_SPRING_DAMPING 0.30f
/** What a landing gives it, per pixel a second of the speed it lands at beyond a soft landing (a
 *  fall across the screen flattens an eye by an eighth), ... */
#define EYES_JELLY_LANDING 0.011f
/** ... a finger on an eye (it spreads by a tenth under it), ... */
#define EYES_JELLY_POKE 6.0f
/** ... and reopening after a blink (it opens a twentieth too far, and settles). */
#define EYES_JELLY_BLINK_POP 3.0f
/** In a look to a side the eye on that side leads: the other trails it by this long, this far at
 *  most. */
#define EYES_GAZE_LEAD_MS 12
#define EYES_GAZE_LEAD_MAX_PX 6.0f
/** The lids follow the gaze this long after the eye. */
#define EYES_GAZE_LID_LAG_MS 60
/** Eyes that grow part and eyes that shrink come closer, as a face that comes near or backs away:
 *  the distance between them changes by this share of their change of width. */
#define EYES_DEPTH_SPREAD 0.30f
/** A look the face decides on its own, when it is at least this wide (a share of the gaze's
 *  range): the gaze first goes this share of the way backwards, for this long (the anticipation
 *  that says a move is coming), then dips on its way by this share of the way across, over this
 *  long (an arc, not a ruler's line). Never for a look that answers something, nor in a
 *  conversation. */
#define EYES_GLANCE_MIN 0.25f
#define EYES_GLANCE_WIND_UP 0.12f
#define EYES_GLANCE_WIND_UP_MS 110
#define EYES_GLANCE_ARC 0.16f
#define EYES_GLANCE_ARC_MS 240
/** A scene may take the eyes off the screen (under it, out by a side): the looks of its steps
 *  that say so go this many times further than a look on the screen, far enough for both eyes
 *  to be gone (test_acting). */
#define EYES_OFFSTAGE_REACH 4.5f

/* ---------------------------------------------------------------------------------------------
 * Eyes - life at rest (milliseconds unless said otherwise)
 * ------------------------------------------------------------------------------------------- */

/** A blink comes between these two delays after the previous one. */
#define EYES_BLINK_MIN_MS 2000
#define EYES_BLINK_MAX_MS 6000
/** A blink: the lid comes down, holds, goes back up more slowly. */
#define EYES_BLINK_CLOSE_MS 80
#define EYES_BLINK_HOLD_MS 50
#define EYES_BLINK_OPEN_MS 200
/** The second eye blinks this long after the first (a random value in the range). */
#define EYES_BLINK_OFFSET_MIN_MS 25
#define EYES_BLINK_OFFSET_MAX_MS 40
/** Share of blinks that are doubled, in percent, and the pause between the two. */
#define EYES_BLINK_DOUBLE_PERCENT 12
#define EYES_BLINK_DOUBLE_GAP_MIN_MS 40
#define EYES_BLINK_DOUBLE_GAP_MAX_MS 90
/** Share of blinks that stop short of closing, in percent, and how far those go. */
#define EYES_BLINK_PARTIAL_PERCENT 15
#define EYES_BLINK_PARTIAL_DEPTH 0.6f
/** A blink flattens the eye a little as it closes. */
#define EYES_BLINK_SQUASH 0.06f
/** A closed eye is never absent: the two lids meet on a line this thick, at this share of the
 * eye's height from its top (the upper lid travels further than the lower one), hanging in its
 * middle by this share of the eye's half height at rest (0: a straight line, as the lids are). */
#define EYES_BLINK_LINE_PX 6.0f
#define EYES_BLINK_MEET 0.60f
#define EYES_BLINK_BEND 0.0f
/** A jump of the gaze at least this wide (1 = the whole range) comes with a blink. */
#define EYES_BLINK_SACCADE_JUMP 0.55f
/** A change of face at least this large (on the eye that changes most: the shares of width and
 *  height, the lids, the lid's slant counted twice) comes with a blink that hides it, as
 *  animators do, if the last blink is at least this old. Not for eyes closed or tiny. */
#define EYES_BLINK_FACE_CHANGE 0.4f
#define EYES_BLINK_FACE_CHANGE_MIN_MS 800
/** The gaze moves to a new place between these two delays. */
#define EYES_SACCADE_MIN_MS 1400
#define EYES_SACCADE_MAX_MS 4200
/** Between two moves the gaze is never quite still: tiny shifts, this often, this far. */
#define EYES_MICRO_SACCADE_MIN_MS 700
#define EYES_MICRO_SACCADE_MAX_MS 1900
#define EYES_MICRO_SACCADE_REACH 0.05f
/** A little scene is played at rest between these two delays. */
#define EYES_IDLE_SCENE_MIN_MS 12000
#define EYES_IDLE_SCENE_MAX_MS 30000
/**
 * What keeps the scenes of rest from reading as a clock (the lesson of LIA's web face, ADR-294:
 * phrases, not a cadence; no two performances alike). About one scene in three is followed, a
 * moment later, by a second one: a phrase of two, then the long pause again. And each
 * performance is drawn a little quicker or slower, its looks a little shorter or further, within
 * bounds that keep it the same scene (its shortest step stays a fifth of a second).
 */
#define EYES_SCENE_ENCORE_PERCENT 33
#define EYES_SCENE_ENCORE_MIN_MS 900
#define EYES_SCENE_ENCORE_MAX_MS 2200
#define EYES_SCENE_TEMPO_MIN 0.88f
#define EYES_SCENE_TEMPO_MAX 1.18f
#define EYES_SCENE_REACH_MIN 0.85f
#define EYES_SCENE_REACH_MAX 1.10f
/** A scene of rest just played is held back for this many others, then comes back into the draw
 *  little by little, whole once EYES_SCENE_MEMORY others have played: one visit (a touch, then the
 *  minutes until the face dozes off) shows about fourteen, and it is a visit that must not repeat
 *  itself (the owner, 2026-12-25: « toujours les mêmes qui reviennent »; three and a half scenes
 *  of one visit were seen again in it when only the last three were held back). */
#define EYES_SCENE_HELD_BACK 3
#define EYES_SCENE_MEMORY 16
/** Rest without any solicitation before the eyes get drowsy, then how long before they sleep. */
#define EYES_SLEEP_AFTER_MS 240000
#define EYES_DROWSY_MS 20000
/** Drowsy eyes blink this many times slower, and this much sooner (share of the usual delay). */
#define EYES_DROWSY_BLINK_SLOWNESS 2.4f
#define EYES_DROWSY_BLINK_RATE 0.6f
/** Breathing, seen at rest (the owner, 17/12: « une légère variation de taille régulière », and
 *  on this screen nothing subtle is seen): a breath lasts EYES_BREATH_PERIOD_MS, each one up to
 *  EYES_BREATH_VARIATION longer or shorter and up to EYES_BREATH_DEPTH_VARIATION deeper or
 *  shallower than the last, as a living thing's; breathing in takes EYES_BREATH_INHALE_SHARE of
 *  it (the quicker part). The eyes rise by EYES_BREATH_AMPLITUDE_PX and swell: EYES_BREATH_SCALE
 *  taller, EYES_BREATH_WIDTH_SHARE of that wider. Asleep: slower and deeper. A conversation
 *  holds its breath (the owner's decision, 2026-12-22: the listening face held, still between
 *  two beats, where it breathed livelier than at rest until then): what moves there is what
 *  means something, and a pose held sends nothing to the screen (measured the same day on the
 *  1.75C: the drawing 23 to 35 % of its core in a conversation, the eyes sent 45 to 70 times a
 *  second). */
#define EYES_BREATH_PERIOD_MS 4200
#define EYES_BREATH_VARIATION 0.12f
#define EYES_BREATH_DEPTH_VARIATION 0.2f
#define EYES_BREATH_INHALE_SHARE 0.4f
#define EYES_BREATH_AMPLITUDE_PX 3.0f
#define EYES_BREATH_SCALE 0.06f
#define EYES_BREATH_WIDTH_SHARE 0.6f
#define EYES_SLEEP_BREATH_PERIOD_MS 6000
#define EYES_SLEEP_BREATH_AMPLITUDE_PX 3.0f
/** Screen protection: the whole face drifts slowly inside this range. */
#define EYES_DRIFT_RANGE_PX 6.0f
#define EYES_DRIFT_PERIOD_X_S 173.0f
#define EYES_DRIFT_PERIOD_Y_S 211.0f

/* ---------------------------------------------------------------------------------------------
 * Eyes - reactions
 * ------------------------------------------------------------------------------------------- */

/** A posture that lasts becomes the rest in about this time, whatever the stand: the eyes roll
 *  from it. */
#define EYES_TILT_ADAPT_MS 2500
/** The two eyes are marbles (the owner, 17/12: « deux billes sur un plateau, je bouge le
 *  plateau, elles bougent avec le mouvement »): what the device feels beyond its rest (a tilt,
 *  a push, as the accelerometer feels both) rolls them at once across the screen (never up or
 *  down it: EYES_UPSIDE_DOWN_FROM_G), as far as the screen lets them
 *  for this much of it (in g: about a 27-degree tilt); a twirl flings them outwards, this many
 *  times as hard as physics says (the bowl that holds them being the gravity spring). */
#define EYES_MARBLE_ROLL_FULL_G 0.45f
#define EYES_MARBLE_FLING 1.5f
/** Gravity: turned on a side or upside down, the eyes fall to the low edge and rest this far
 *  from it; turned on a side, the eye above falls onto the other, their distance shrinking by
 *  this much, but the dark space between them never narrower than the next value, however wide
 *  the eyes are (a wide expression, the eye on the side of the gaze). Standing upright or lying
 *  flat nothing pulls them (a tilt or a push rolls them: EYES_MARBLE_*). Unlike a tilt, gravity
 *  is never forgotten. An eye falls as things fall, faster and faster (this acceleration, in
 *  pixels per second per second, for one g: a tenth of the real one at the screen's scale, the
 *  real one being too fast to see, a twentieth reading as marbles in syrup, 17/12), and bounces
 *  when it lands, keeping this share of its speed; it goes back up to its place on a spring. */
#define EYES_GRAVITY_FLOOR_PX 16.0f
/** Upside down is the one posture that takes the eyes from their height (the owner, 2026-12-22:
 *  « sauf scène ou tête en bas, laisser les yeux bien centrés verticalement »): they fall to the
 *  top edge from this much of gravity towards it (in g; standing on its head the device feels
 *  1), and not at all before. Lying on a desk that leans towards its top edge (measured on the
 *  owner's that day: 0.13 g) or taken in hand from there, the device is not upside down. 0.35 is
 *  the top edge some 20 degrees under the bottom one. */
#define EYES_UPSIDE_DOWN_FROM_G 0.35f
#define EYES_GRAVITY_SQUEEZE_PX 32.0f
#define EYES_GRAVITY_MIN_SPACE_PX 12.0f
#define EYES_GRAVITY_FALL_PX_S2 13000.0f
#define EYES_GRAVITY_BOUNCE 0.30f
#define EYES_GRAVITY_SPRING_HZ 3.5f
#define EYES_GRAVITY_SPRING_DAMPING 0.75f
/**
 * The face's mood (eyes.h, eyes_mood_t): the five axes of the web face's acting context, so that
 * LIA's own mood can be given to it one day. It explains what the face does when nothing asks:
 * its face at rest, how lively it is, which little scene it plays, how it takes a touch. Each
 * axis leans back to its rest in its own time: contentment and a sulk last minutes, a fright
 * less, the interest of a moment a minute. Pleasure rests a little above the middle: left
 * alone, the face is at peace, not blank.
 */
#define EYES_MOOD_REST_PLEASURE 0.10f
#define EYES_MOOD_REST_AROUSAL 0.0f
#define EYES_MOOD_REST_DOMINANCE 0.0f
#define EYES_MOOD_REST_CURIOSITY 0.30f
#define EYES_MOOD_REST_ENGAGEMENT 0.0f
#define EYES_MOOD_PLEASURE_SETTLE_MS 300000.0f
#define EYES_MOOD_AROUSAL_SETTLE_MS 90000.0f
#define EYES_MOOD_DOMINANCE_SETTLE_MS 120000.0f
#define EYES_MOOD_CURIOSITY_SETTLE_MS 60000.0f
#define EYES_MOOD_ENGAGEMENT_SETTLE_MS 45000.0f
/** How much of the day's curve (mood.c: drowsy in the small hours, liveliest late in the morning,
 *  a dip after lunch, winding down in the evening) moves the rest of the arousal: 1 the whole
 *  curve, 0 none. Without a known hour, none. */
#define EYES_MOOD_DAY_SWING 1.0f
/** How far the bond (eyes_set_bond: how well the face knows the person, how much it misses them)
 *  moves the rest of the pleasure, at its warmest and at its coldest. With the rest above, a
 *  face that knows its person well leans back to just under contentment (the bounds below: any
 *  small pleasure makes it content, and it stays so until something sours it); one left alone
 *  for days leans to a little under nothing: it sighs and sulks now and then (the casting), and
 *  meets who comes back with a huff. 0: the bond moves nothing. */
#define EYES_MOOD_BOND_SWING 0.22f
/**
 * What a mood shows at rest (never in a conversation: a state keeps its face). The face: sulky
 * under a pleasure, weary under an arousal, content above a pleasure, each kept until the mood
 * is clearly another (the second bound: a mood on a bound does not make the face flicker).
 * Pushed to anger (six pokes), the face is under the sulk's bound; one stroke does not make a
 * face content, being held and stroked does.
 */
#define EYES_MOOD_SULK_BELOW (-0.30f)
#define EYES_MOOD_SULK_UNTIL (-0.18f)
#define EYES_MOOD_WEARY_BELOW (-0.35f)
#define EYES_MOOD_WEARY_UNTIL (-0.22f)
#define EYES_MOOD_CONTENT_ABOVE 0.35f
#define EYES_MOOD_CONTENT_UNTIL 0.22f
/** Its pace: for an arousal of 1, the time between two blinks, two looks, two little scenes is
 *  this share shorter, a breath this share shorter, and sleep comes this share later (as much
 *  longer, or sooner, for an arousal of -1); never beyond a half and one and six tenths. */
#define EYES_MOOD_BLINK_PACE 0.25f
#define EYES_MOOD_GAZE_PACE 0.35f
#define EYES_MOOD_SCENE_PACE 0.40f
#define EYES_MOOD_BREATH_PACE 0.20f
#define EYES_MOOD_SLEEP_PACE 0.60f
#define EYES_MOOD_PACE_MIN 0.5f
#define EYES_MOOD_PACE_MAX 1.6f
/** Its gaze: it wanders this much further for a curiosity of 1 above its rest; it comes back to
 *  the person this many times in a hundred more often for an engagement of 1; sulking, it turns
 *  from a finger by this share of where the finger is. */
#define EYES_MOOD_CURIOSITY_REACH 0.6f
#define EYES_MOOD_ENGAGED_HOME_PERCENT 50.0f
#define EYES_MOOD_SULK_LOOK_AWAY 0.6f
/** Repeated taps on an eye within this time annoy, then anger. */
#define EYES_TAP_MEMORY_MS 4000
#define EYES_TAPS_TO_ANNOY 3
#define EYES_TAPS_TO_ANGER 6
/** This many caresses within the same time bring hearts. */
#define EYES_STROKES_TO_LOVE 3
/** How long a shake leaves the eyes dizzy. */
#define EYES_DIZZY_MS 3000

/* ---------------------------------------------------------------------------------------------
 * Eyes - voices
 * ------------------------------------------------------------------------------------------- */

/** How fast the eyes follow a sound level: rising, then falling. Slow enough not to flicker. */
#define EYES_SOUND_ATTACK_MS 70
#define EYES_SOUND_RELEASE_MS 240
/** How much taller the eyes get with the voice being spoken (as much as a frame may change
 *  without flickering: test_director, a_voice_never_makes_the_eyes_flicker), and with the voice
 *  being heard. */
#define EYES_SPEAK_OPEN_GAIN 0.14f
#define EYES_HEAR_OPEN_GAIN 0.06f
/** While speaking, the lower lids rise with the voice: the smile follows the words. */
#define EYES_SPEAK_SMILE_GAIN 0.06f
/** While speaking, the voice lifts the whole face by this much at its loudest, syllable by
 *  syllable, as a head moves while it talks (the owner, 17/12: too still while LIA spoke; the
 *  gaze itself stays on the person). */
#define EYES_SPEAK_BOB_PX 8.0f
/** While speaking, an accent of the voice (a loud moment, EYES_EMPHASIS_*) lifts the face this
 *  much for an instant, as a head beats the stress of a phrase: the rhythm of the speech is seen
 *  (the voice level alone moves the eyes by a few pixels, which reads as still). */
#define EYES_SPEAK_BEAT_PX 12.0f
/** A loud moment of speech lifts the eyes for an instant: not more often than this, and the
 *  lift fades over this long. */
#define EYES_EMPHASIS_LEVEL 0.7f
#define EYES_EMPHASIS_GAIN 0.10f
#define EYES_EMPHASIS_EVERY_MS 1100
#define EYES_EMPHASIS_FADE_MS 300
/** A speaker blinks where a phrase ends: a pause after this much speech (above
 *  EYES_LISTEN_LEVEL, a pause below half of it). */
#define EYES_PHRASE_MS 600
/** While the person speaks, the eyes nod now and then: above this level, between these delays. */
#define EYES_LISTEN_LEVEL 0.2f
#define EYES_LISTEN_NOD_MIN_MS 2200
#define EYES_LISTEN_NOD_MAX_MS 4500

/* ---------------------------------------------------------------------------------------------
 * Inputs - touch
 * ------------------------------------------------------------------------------------------- */

/** A touch this short, that moved this little, is a tap. The same little move is allowed to a
 *  long press: a finger pressed on the glass flattens and drifts (20 px over a 2.7 s press,
 *  measured on the device); 16 px is a phone's touch slop at this screen's density. */
#define INPUTS_TAP_MAX_MS 250
#define INPUTS_TAP_MAX_MOVE_PX 16.0f
/** A second tap ending this soon after the first is a double tap. */
#define INPUTS_DOUBLE_TAP_MS 350
/** A touch held this long without moving is a long press. */
#define INPUTS_LONG_PRESS_MS 700
/** A caress: a finger whose path spans at least this much of the screen (along or across),
 *  during at least this long, and slowly. */
#define INPUTS_STROKE_MIN_MOVE_PX 60.0f
#define INPUTS_STROKE_MIN_MS 250
#define INPUTS_STROKE_MAX_SPEED_PX_S 900.0f
/** A circle: the finger's path turns by this much in all, read every few pixels, a little at a
 *  time (a turn back is not a circle), over at least this much of the screen both ways. */
#define INPUTS_CIRCLE_MIN_TURN_DEG 300.0f
#define INPUTS_CIRCLE_STEP_PX 6.0f
#define INPUTS_CIRCLE_MAX_TURN_STEP_DEG 60.0f
#define INPUTS_CIRCLE_MIN_SIZE_PX 30.0f
/** A flick: a swipe that is no caress, shorter than one (INPUTS_STROKE_MIN_MS) or faster than
 *  any (INPUTS_STROKE_MAX_SPEED_PX_S), that ends at least this far from where it began, straight
 *  (three millimetres on this screen: twice a tap's allowance). */
#define INPUTS_FLICK_MIN_MOVE_PX 40.0f
/** A tickle: a finger that has turned back this many times, ... */
#define INPUTS_TICKLE_REVERSALS 4
/** ... at this many turns back a second at least since it landed, however fast it goes.
 *  Measured on the device (2026-12-18): a tickle taken for a caress by a rule of speed (900 px a
 *  second) turned back 7 times in 3.4 s at 781 px a second; the tickles it saw, 8 times in 1.2 s;
 *  caresses, once or twice in 1 to 6 s. */
#define INPUTS_TICKLE_TURNS_PER_S 1.5f
/** A long press still held this long after the finger landed is said once more (the answer to
 *  the long press itself, hearts for three seconds and a half, is over by then). */
#define INPUTS_LONG_HOLD_MS 4500
/** A knock (inputs/knock.h) is a double tap whose first tap lands on a glass left alone this
 *  long: it opens a conversation, where a double tap in the middle of play only plays. The
 *  owner's rule (2026-12-18); the length is written before any day of use. */
#define INPUTS_KNOCK_CALM_MS 2000
/** A finger the touch controller has said nothing about for this long is taken as lifted. */
#define INPUTS_TOUCH_LOST_MS 200

/* ---------------------------------------------------------------------------------------------
 * Inputs - motion (accelerations in g, in the screen's axes: x right, y down, z out of it)
 * ------------------------------------------------------------------------------------------- */

/** Samples of the motion sensor per second. */
#define INPUTS_MOTION_HZ 100
/** Gravity is the acceleration smoothed over about this long: what a tilt is read from. The
 *  posture right now is smoothed over a few samples only: what being picked up is read from. */
#define INPUTS_GRAVITY_MS 250
#define INPUTS_POSTURE_MS 40
/** A shake: this many swings of the device, back and forth, each beyond this acceleration,
 *  within this long. After one, none for a while. */
#define INPUTS_SHAKE_SWINGS 4
#define INPUTS_SHAKE_LEVEL_G 0.8f
#define INPUTS_SHAKE_WINDOW_MS 900
#define INPUTS_SHAKE_QUIET_MS 2500
/** A fall: almost no acceleration at all (the device falls with gravity) for this long. */
#define INPUTS_FREEFALL_G 0.35f
#define INPUTS_FREEFALL_MS 120
/** Lying face down: the screen turned towards the ground (within 37 degrees) for this long. It
 *  is turned back up once less than 60 degrees from down. */
#define INPUTS_FACE_DOWN_COS 0.8f
#define INPUTS_FACE_DOWN_MS 2000
#define INPUTS_FACE_UP_COS 0.5f
#define INPUTS_FACE_UP_MS 300
/** At rest: shaken by less than this, for this long. Picked up from rest: tilted by this many
 *  degrees, or moved beyond this acceleration for this long (a tap on the screen is shorter). */
#define INPUTS_REST_LEVEL_G 0.05f
#define INPUTS_REST_MS 3000
#define INPUTS_PICKUP_TILT_DEG 12.0f
#define INPUTS_PICKUP_LEVEL_G 0.2f
#define INPUTS_PICKUP_MS 90
/** Kept upside down: up within this cosine of the bottom of the screen (45 degrees), for this
 *  long. Said once a stay. */
#define INPUTS_UPSIDE_COS 0.7f
#define INPUTS_UPSIDE_MS 4000
/** A landing: after a fall, the device lying still (INPUTS_REST_LEVEL_G) for this long, no
 *  later than this after the fall ended (carried about longer, the fall is an old story). */
#define INPUTS_LANDED_MS 800
#define INPUTS_LANDED_WITHIN_MS 5000
/** Bring-up: each jolt of the device (what moves it beyond gravity by this much, until it has
 *  stayed under it this long) is logged with its figures. A knock on the table and a device set
 *  down have no recognizer yet: their thresholds are read from such a trace first
 *  (COMPANION_QUALITY). 0 once that is done. */
#define INPUTS_LOG_JOLTS 0
#define INPUTS_JOLT_LEVEL_G 0.15f
#define INPUTS_JOLT_QUIET_MS 80

/* ---------------------------------------------------------------------------------------------
 * Inputs - turns (the gyroscope, in degrees per second; inputs/rotation.h)
 * ------------------------------------------------------------------------------------------- */

/** A gyroscope at rest reads its offset, a few degrees per second. Still this long (the
 *  accelerometer says so), it is taken as the mean of what was read, from readings below the
 *  next value; then followed over the time after, from readings this close to it only: a slow
 *  turn of the hand is a turn, never an offset. */
#define INPUTS_GYRO_FIRST_MS 500
#define INPUTS_GYRO_FIRST_MAX_DPS 25.0f
#define INPUTS_GYRO_FOLLOW_MS 4000
#define INPUTS_GYRO_TRACK_DPS 3.0f
/** The offset taken away, rates below this read nothing, and above it the cut is soft: the
 *  sensor's noise (13 mdps/√Hz, a tenth of a degree per second at this rate) and what the offset
 *  drifts between two rests. */
#define INPUTS_GYRO_DEADBAND_DPS 1.0f
/** A spin: turned this far, all axes together, a turn counting for about this long (twirled in
 *  the hand, a spin within a second; a flick of the wrist or a slow turn never is). After one,
 *  none for a while. */
#define INPUTS_SPIN_DEG 300.0f
#define INPUTS_SPIN_MEMORY_MS 800
#define INPUTS_SPIN_QUIET_MS 3000

/* ---------------------------------------------------------------------------------------------
 * Inputs - buttons
 * ------------------------------------------------------------------------------------------- */

/** A button's level must hold this long to count: contacts bounce. */
#define INPUTS_BUTTON_DEBOUNCE_MS 30
/** A press released before this is a short press. */
#define INPUTS_BUTTON_SHORT_MAX_MS 600
/** Held this long, a press is a long one. PWR: a clean restart. BOOT: held for less (it is
 *  pressed more often), until the session of listening takes it over. */
#define INPUTS_BUTTON_PWR_LONG_MS 2000
#define INPUTS_BUTTON_BOOT_LONG_MS 700
/** How often the buttons are read. */
#define INPUTS_BUTTON_HZ 50

/** The task that reads the touch, the motion sensor and the buttons. */
#define INPUTS_TASK_STACK_BYTES 4096
#define INPUTS_TASK_PRIORITY 5
#define INPUTS_TASK_CORE 0
/** How often the gravity is passed on to the eyes. */
#define INPUTS_GRAVITY_HZ 30
/** Bring-up: 1 writes one log line per touch, from the controller's own samples (how long, how
 *  many samples, the longest silence between two, the box the finger covered, its path), to
 *  tune the gestures on real fingers; 0 writes none. */
#define INPUTS_LOG_TOUCHES 1

/* ---------------------------------------------------------------------------------------------
 * Network (the person's networks, LIA's address and key: config/user_config.h)
 * ------------------------------------------------------------------------------------------- */

/**
 * Wi-Fi. The strongest of the person's networks in reach is joined; one that failed to join waits
 * before it is tried again, twice as long after each failure, up to the longest. Connected, when
 * the settings name another network, the device looks around after this long at rest, and leaves
 * the one in use only for one stronger by this many decibels (two readings of one signal differ
 * by a few). A network that failed is worth leaving the one in use for after a look's time, twice
 * as long after each failure, up to its own longest: each such try costs the device its
 * connection for a while. A join may take this long. Between two scans that find nothing, it
 * waits from the shortest to the longest, doubling.
 */
#define NET_WIFI_RETRY_BASE_MS 2000
#define NET_WIFI_RETRY_MAX_MS 300000
#define NET_WIFI_LOOK_EVERY_MS 300000
#define NET_WIFI_MOVE_GAIN_DB 10
#define NET_WIFI_MOVE_RETRY_MAX_MS 14400000
#define NET_WIFI_JOIN_TIMEOUT_MS 15000
/* One join in this many is tried with the 802.11b rates (wifi_policy_old_rates), the last of
 * them: a weak network refuses a few in a row too. Of 127 joins read on the 1.75C, at the edge
 * of its reach, 121 had taken three tries at most, 9 of them three. */
#define NET_WIFI_OLD_RATES_TRY 4
#define NET_WIFI_SCAN_WAIT_MIN_MS 5000
#define NET_WIFI_SCAN_WAIT_MAX_MS 120000

/** The radio at rest once joined (wifi_policy_sleep): it wakes for one beacon of the access point
 *  in this many (a beacon about every 100 ms) and sleeps between (WIFI_PS_MAX_MODEM); during a
 *  session and while joining it never sleeps. At rest the device only waits for the answers to
 *  its own rare requests (LIA's check once per start, the clock every hour): they wait for the
 *  next wake. ESP-IDF's default naps (WIFI_PS_MIN_MODEM) woke it at every DTIM beacon for the
 *  local network's broadcasts and kept it 63 to 114 ms awake each time (2026-12-19: awake 24 to
 *  38 % of the time at rest; 5 to 17 % with this, about 70 wakes a minute; with the default
 *  interval of 3, 34 %). */
#define NET_REST_LISTEN_BEACONS 10

/** What the network in use carries (net/link_probe.h): asked at rest by a burst of echoes to the
 *  access point's own side, each about as large as what a voice sends. As many go at once as the
 *  stack keeps answers unread (DEFAULT_RAW_RECVMBOX_SIZE, lwipopts.h); when nothing comes back,
 *  they are given up after a while, longer than a network that carries next to nothing takes to
 *  bring them back; the burst ends once enough came back, or after its longest. Each one lost
 *  counts for the time it costs a voice, whose connection sends it again only once its far end has
 *  missed it: a round trip to the provider. */
#define NET_LINK_ECHO_PAYLOAD_BYTES 1400
#define NET_LINK_WINDOW 6
#define NET_LINK_ECHOES 24
#define NET_LINK_LOST_MS 1000
#define NET_LINK_BURST_MAX_MS 1500
#define NET_LINK_LOSS_COST_MS 200
/** When it is asked, and what is believed of it (net/link_watch.h). A network that carries plenty
 *  for any voice (little more than the most demanding asks: a press waits for the answer) is
 *  asked once; under that, twice, this long apart. Asked soon after a join or a conversation, then
 *  this often, and as soon as the signal has moved by this much. A signal at least this strong is
 *  the access point's close by. Without any network for this long, the device has none: until then
 *  it may only be changing networks. */
#define NET_LINK_PLENTY_BYTES_PER_S 100000
#define NET_LINK_AGAIN_MS 500
#define NET_LINK_FIRST_MS 3000
#define NET_LINK_EVERY_MS 60000
#define NET_LINK_SIGNAL_STEP_DB 6
#define NET_LINK_STRONG_DBM (-60)
#define NET_LINK_GRACE_MS 20000

/** The time server: the clock is set from the board's clock at start, then from this server. */
#define NET_NTP_SERVER "pool.ntp.org"

/** HTTP: how long a request may take at most, and the largest answer it may bring. */
#define NET_HTTP_TIMEOUT_MS 10000
/** The network stack sends again what nothing acknowledges: after a first wait, then twice it,
 *  then four times it (1, 3, 7, 15 first waits after the first sending). That first wait is what
 *  the stack measured of the link, in ticks of this long (net.c holds it to the stack's timer),
 *  three at least: 0.6 s on a good link, up to 2 s on a slow one. The waits set against those
 *  instants are held to them by tests/host/test_resending.c. */
#define NET_TCP_TICK_MS 200
#define NET_TCP_FIRST_WAIT_MIN_TICKS 3
#define NET_TCP_FIRST_WAIT_MAX_TICKS 10
#define NET_HTTP_MAX_BODY_BYTES 16384

/** The network's task: its stack, its priority, the core it runs on. */
#define NET_TASK_STACK_BYTES 6144
#define NET_TASK_PRIORITY 4
#define NET_TASK_CORE 0

/* ---------------------------------------------------------------------------------------------
 * Audio (the ES8311 codec's speaker; the microphones: the 1.8's ES8311, the 1.75C's ES7210)
 * ------------------------------------------------------------------------------------------- */

/** The voice's rate: 16 kHz, 16-bit samples (Opus both ways, spec § 6.8). */
#define AUDIO_SAMPLE_RATE_HZ 16000
#define AUDIO_BITS_PER_SAMPLE 16
/** The 1.8's microphone (its ES8311), its two gains, measured on the device (plan T9,
 *  2026-12-16). The analog input clips 22 dB under digital full scale: a 15 dB preamplifier (0 to
 *  30, by 3; the driver's 30 let the speaker's echo clip it from volume 60, 15 from volume 90)
 *  keeps it clear up to volume 80; then 18 dB of digital gain (6 dB steps) puts that ceiling just
 *  under full scale. A voice at 25 cm then arrives near -60 dBFS: the front end raises it after
 *  the echo cancelling. */
#define AUDIO_1_8_MIC_PREAMP_DB 15
#define AUDIO_1_8_MIC_GAIN_DB 18.0f
/** The 1.75C's microphones (an ES7210, its amplifier 0 to 37.5 dB). On its bench (2026-12-21), at
 *  24 dB a voice spoken at 30 cm arrived at -40 to -53 dBFS, peaks -25: some 15 dB above the
 *  1.8's working level. 12 dB brings it near that level, so the front end (its linear gain, its
 *  automatic gain) sees what it was set for. Provisional: to read again in a conversation. */
#define AUDIO_1_75C_MIC_GAIN_DB 12.0f
/** The speaker's own signal, on the ES7210's third input, comes some 30 dB under the codec's
 *  output (-52 dBFS, peak -35, at the loudest volume, measured 2026-12-22): raised by this much
 *  it peaks 8 dB under full scale there, clear of its input's noise and of clipping; an echo
 *  canceller takes no more of the echo out than its reference stands clear of its own noise
 *  (the sound bench found 27 dB by itself, livekit_trial/echo_bench.c). */
#define AUDIO_REFERENCE_GAIN_DB 27.0f
#define AUDIO_REFERENCE_INPUT 2 /* the ES7210's third input, as its driver numbers them */
/** The microphone's level the person sets on the status card (board/mic_level.h): 50 is the gain
 *  above, each point this much more or less (0 to 100: 15 dB either way), on the stage's steps:
 *  the 1.8's preamplifier (0 to 30 dB by 3), the 1.75C's amplifier (0 to 37.5 dB, by 3 here). */
#define MIC_LEVEL_DB_PER_POINT 0.3f
#define MIC_LEVEL_STEP_DB 3.0f
#define AUDIO_1_8_PREAMP_MAX_DB 30.0f
#define AUDIO_ES7210_GAIN_MAX_DB 37.5f

/* ---------------------------------------------------------------------------------------------
 * LIA's Live door (the person's Live direct session, opened with the device's key)
 * ------------------------------------------------------------------------------------------- */

/** The provider a server of the first contract opens for this device: its wire (a LiveKit room)
 *  is the one such a server knows. From LIA_DOOR_CONTRACT_WIRES the device declares the wires it
 *  speaks instead, and LIA opens the account's Live choice on one of them (design 2026-12-17). */
#define LIA_DEVICE_LIVE_PROVIDER "fishaudio"
/** The door's contract (LIA's `/config`, `features.external_access_audio_direct_contract`): 1,
 *  the device names its provider; from 2, it declares its wires. A server publishes the highest
 *  it speaks; a page that names none is of the first. */
#define LIA_DOOR_CONTRACT_WIRES 2
#define LIA_DOOR_CONTRACT_MAX 1000
/** The wires a device declares at most (the door takes 8). */
#define LIA_DEVICE_WIRES_MAX 8
/** The largest answer the door may give, in bytes: an opening carries the provider's setup, its
 *  tools declared (about 51 KB for 60, measured 2026-12-17) beside the mandate. In PSRAM. */
#define LIA_ANSWER_MAX (128 * 1024)
/** The highest price, conversion rate and ceiling the meter believes (USD, EUR): a figure beyond
 *  is no figure (LIA's own bounds are far below). */
#define LIA_METER_FIGURE_MAX 1000000

/** The longest session identifier LIA names (the door takes 64), and a word it answers with
 *  (a provider, a transport, an activity's kind). */
#define LIA_SESSION_ID_MAX 64
#define LIA_WORD_MAX 32
/** The provider's credential as LIA hands it over whole (Fish Audio: its session token).
 *  Measured 2026-12-16: ~3.7 KB, its room token ~3.5 KB; the token is the vendor's, opaque and
 *  free to grow: twice the measure. The WebSocket's opening request is sized on it
 *  (sdkconfig.defaults, CONFIG_WS_BUFFER_SIZE). */
#define LIA_CREDENTIAL_MAX 8192
/** The sentence the voice says when a lookup cannot reach LIA, in bytes. */
#define LIA_LINE_MAX 512
/** A lookup's answer, in bytes: LIA reduces it to what a voice can say (about 2000 tokens). */
#define LIA_TOOL_TEXT_MAX 12288
/** What the device sends of a lookup: the tool's name (the door takes 120 characters) and its
 *  arguments as the voice filled them, in bytes. */
#define LIA_TOOL_NAME_MAX 120
#define LIA_TOOL_ARGS_MAX 2048
/** A lookup answers before the agent stops waiting: this much before its wait; an agent that
 *  waits less than twice this gets half its wait. When the provider names no wait, this one. */
#define LIA_TOOL_DEADLINE_MARGIN_MS 1500
#define LIA_TOOL_DEFAULT_WAIT_S 15
/** A turn's text per role, in bytes, once cut to the characters LIA keeps. */
#define LIA_TURN_TEXT_MAX_BYTES 8192
/** Turns waiting for LIA at most; a turn beyond them is dropped and counted. Lookups the agent
 *  waits for at once, at most (it waits for each in silence; a provider asks them one by one). */
#define LIA_TURNS_PENDING_MAX 16
#define LIA_TOOLS_PENDING_MAX 4
/** The id the voice gives a lookup, to answer it. */
#define LIA_CALL_ID_MAX 64
/** The end's technical detail (the door takes 200 characters) and the provider's id of the
 *  conversation (128, letters, digits, `_` and `-`). */
#define LIA_END_DETAIL_MAX 200
#define LIA_CONVERSATION_ID_MAX 128
/** A discussion's name, in characters, as the door takes it. */
#define LIA_DISCUSSION_MAX 500
/** A request's body at most, in bytes: a turn's two texts escaped in the worst case (a control
 *  byte is written as six, \u00XX), so that no turn is ever lost to its escaping. In PSRAM. */
#define LIA_REQUEST_MAX (2 * 6 * LIA_TURN_TEXT_MAX_BYTES + 256)
/** A turn or an end that met no answer is tried again this many times, this long apart
 *  (doubling); a lookup is never tried again: the agent would have stopped waiting. */
#define LIA_RETRY_ATTEMPTS 3
#define LIA_RETRY_WAIT_MS 2000
/** An opening waits longer for its answer than any other call. On a weak link the network stack
 *  goes on sending a request again once the call has given up (NET_TCP_TICK_MS), and one given up
 *  at NET_HTTP_TIMEOUT_MS reached LIA half a second later: LIA opened a session for nobody, and
 *  refused every start after it as « already talking » until the person ended it from LIA's page
 *  (2026-12-22, read on both sides). So whatever the link's first wait, the request is sent four
 *  times at least within the wait, and never in its last LIA_OPEN_ANSWER_MS, what LIA takes to
 *  open (1.2 to 1.9 s) and its answer to come back. */
#define LIA_OPEN_ANSWER_MS 2300
#define LIA_OPEN_WAIT_MS 17500
/** The door's task: its stack, its priority (below the network's), the core it runs on. */
#define LIA_CLIENT_STACK_BYTES 8192
#define LIA_CLIENT_PRIORITY 3
#define LIA_CLIENT_CORE 0
/** The longest wait an agent may hold for a lookup, in seconds; a longer one is no wait. */
#define LIA_TOOL_WAIT_MAX_S 600

/* ---------------------------------------------------------------------------------------------
 * The listening (spec § 6.4)
 * ------------------------------------------------------------------------------------------- */

/** Five minutes without speech from either side and no lookup in flight end the session. */
#define LISTEN_IDLE_TIMEOUT_MS (5 * 60 * 1000)
/** An extension the door did not grant is asked again this long after. */
#define LISTEN_EXTEND_RETRY_MS 30000
/** While the session opens and the room is joined (6 to 10 s measured), « Patiente un peu… »
 *  is said again this often, so that it stays on the screen (a line holds DISPLAY_NOTICE_HOLD_MS)
 *  until the green dot or a refusal speaks instead (the owner's word, 2026-12-17). */
#define LISTEN_WAITING_NOTICE_EVERY_MS 1500
/** LIA keeps an account's slot while it closes the last session's books (the words of a direct
 *  session relayed as a turn of the chat: 12 to 40 s measured on the production instance,
 *  2026-12-22) and refuses a start meanwhile under a code of its own, `session_closing`. The
 *  device then asks the door again by itself, this long after each such refusal and this many
 *  times: with the press, five openings in forty seconds, within what one key may ask the door
 *  in a minute (LIA_DOOR_OPENINGS_PER_MINUTE: LIA's default,
 *  EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_KEY_DEFAULT; an instance set lower answers
 *  « too many tries », which the device says). */
#define LISTEN_REOPEN_EVERY_MS 10000
#define LISTEN_REOPEN_TRIES 4
#define LIA_DOOR_OPENINGS_PER_MINUTE 6
/** The first time, the door is asked again sooner: a session with nothing to relay (one this
 *  device's own start has just closed, an opening whose answer was lost) is closed within a
 *  second or two (1.5 s measured on the production instance, 2026-12-22). A door that only
 *  answers « busy » is asked again the same way: on a LIA that does not tell a session closing
 *  its books from a session under way, it is the same refusal (listening.c). */
#define LISTEN_REOPEN_FIRST_MS 3000
/** On a network too weak for the voice a press launches nothing (net/link_probe.h); pressed again
 *  within this long, LIA is asked all the same which voice it is now: the person may have chosen
 *  there one that asks less, and the device only learns it from an opening. */
#define LISTEN_WEAK_AGAIN_MS 10000
/** At a press the network is asked again what it carries before LIA is asked anything (a tenth to
 *  three tenths of a second on one that carries plenty): what it said last may be a minute old, and
 *  at the edge of its reach it changes sooner (from 400 KB/s to nothing and back within a minute,
 *  the signal the same: 2026-12-26). Its answer is waited for this long, beyond the longest one. */
#define LISTEN_NETWORK_MAX_MS 4500
/** How long each wait may last before the listening gives up on it: an answer lost (a full
 *  queue, a task stuck) must not leave the device stuck, with nobody there to restart it. Each
 *  bound waits beyond the door's and the room's own (an opening ~6.4 s measured against the
 *  production instance: LIA's page read, NET_HTTP_TIMEOUT_MS at most, then its one call,
 *  LIA_OPEN_WAIT_MS at most; a room at most
 *  VOICE_CONNECT_WAIT_MS + VOICE_AGENT_WAIT_MS; an end LIA_RETRY_ATTEMPTS calls and their
 *  waits, ~36 s), so it only catches what they cannot. */
#define LISTEN_OPENING_MAX_MS 45000
#define LISTEN_JOINING_MAX_MS 60000
#define LISTEN_CLOSING_MAX_MS 60000
/** A lookup in flight holds the session open (no silence counts) this long at most: a minute
 *  beyond the longest the door may take one (LIA_TOOL_WAIT_MAX_S), so that an answer lost never
 *  keeps a silent session, and its minutes, for ever. */
#define LISTEN_LOOKUP_MAX_MS (LIA_TOOL_WAIT_MAX_S * 1000LL + 60000)
/** What the eyes take for speech: the microphone's level after the front end (a voice at 25 cm
 *  arrives near -30 dBFS once raised, silence under -60) and the agent's voice as played. A
 *  level counts for this long after it fell, so that the eyes do not flicker between words.
 *  The silence's end counts words transcribed and the agent's voice, never the microphone's
 *  level alone: a room's noise is not speech. */
#define EYES_MIC_SPEECH_DBFS (-45.0f)
#define EYES_VOICE_SPEECH_DBFS (-50.0f)
#define EYES_SPEECH_HOLD_MS 400
/** After the person spoke, or a lookup came back, and before the agent answers, the eyes think,
 *  this long at most. */
#define EYES_THINKING_MAX_MS 6000
/** Once the agent has spoken and has been silent this long, no lookup under way and the person
 *  not speaking, its turn is over: the eyes hand it over (« over to you »). Longer than a pause
 *  between two sentences, and than the moment a person takes to answer an easy question: it is
 *  for one who hesitates. Written before any session was watched with it (COMPANION_QUALITY). */
#define EYES_HAND_OVER_AFTER_MS 1500
/** The levels the eyes move with (0..1): from silence to a loud voice, in dBFS. */
#define EYES_LEVEL_FLOOR_DBFS (-60.0f)
#define EYES_LEVEL_TOP_DBFS (-10.0f)
/** The application's task (it only relays, and never writes the flash: its stack in PSRAM),
 *  its queue, its tick, and how long an answer from the door or the room may wait for a place
 *  in its queue (it drains at each tick: a full queue means a task stuck). */
#define COMPANION_APP_STACK_BYTES 6144
#define COMPANION_APP_PRIORITY 4
#define COMPANION_APP_CORE 0
#define COMPANION_APP_QUEUE_DEPTH 16
#define COMPANION_APP_TICK_MS 100
#define COMPANION_APP_POST_WAIT_MS 500
/** How long after a session's end its memory is counted again, its ends settled (its tasks gone,
 *  its connections closed): what it left behind (sys/memory_census.h, COMPANION_QUALITY R4). */
#define COMPANION_APP_SETTLED_CENSUS_MS 15000

/* ---------------------------------------------------------------------------------------------
 * The voice link (the agent's LiveKit room: @fishaudio/agent-protocol 1.1.0, what LIA's browser
 * speaks)
 * ------------------------------------------------------------------------------------------- */

/** The room's address in the session token, and the token's session id (sent back to LIA as
 *  the provider's conversation when the session ends). */
#define FISH_URL_MAX 256
#define FISH_SESSION_ID_MAX LIA_CONVERSATION_ID_MAX
/** The longest tool result the agent takes, the whole message counted (the vendor's client
 *  refuses beyond it); a longer one is replaced by a short error. */
#define FISH_RESULT_MAX_BYTES 60000
/** Transcription streams followed at once (the SDK's readers on the topic, one each) and the
 *  longest stream id kept (LiveKit names them by UUID, 36 characters). */
#define VOICE_TRANSCRIPT_STREAMS 4
#define VOICE_STREAM_ID_MAX 40
/* Half duplex (the owner's decision, 2026-12-17; voice_capture.h, voice_link/turn_gate.h): no
 * echo cancelling. Measured in four billed sessions (2026-12-16/17): ESP-SR's VoIP echo canceller
 * fell behind the voice ~71 % of the time; its SR one still filled a core beside the eyes, and the
 * Opus encoder then pushed whichever core it shared past its whole. Espressif's own full-duplex
 * references run with no display (Korvo-2), or move the echo cancelling to a dedicated chip.
 *
 * The front end's gains: a fixed linear gain, then ESP-SR's automatic gain (WebRTC) compressing
 * toward a target level, in dB under full scale (tuned on the device with the person speaking,
 * plan T10, step 3). */
#define VOICE_FRONT_END_LINEAR_GAIN 10.0f
#define VOICE_AGC_COMPRESSION_DB 9
#define VOICE_AGC_TARGET_DBFS 3
/** The full-duplex trial (the study's step E2,
 *  docs/superpowers/plans/2026-12-22-companion-full-duplex-175c-etude.md § 7; the owner,
 *  2026-12-22: « le vrai full duplex est la vraie solution »). 1: on a board whose speaker
 *  signal can be asked for beside its microphones (the 1.75C: board/record_format.h), a session
 *  leaves the microphone open while the agent speaks, whatever the wire, and the provider
 *  decides who speaks. ESP-SR's echo canceller, called directly (voice_link/front_end.h), takes
 *  the agent's voice out of the microphone while the speaker sounds it, its tail included, and
 *  rests otherwise: the microphone then goes as it is. The canceller takes 42 to 47 % of the
 *  face's core while it works (COMPANION_QUALITY.md § M): the eyes are held at the slow rate for
 *  that while and no other (voice_link_cancelling), and the microphone's two works change cores
 *  (VOICE_FEED_*, VOICE_SDK_ENCODER_*). Any other board keeps the half duplex. A session is
 *  BILLED as any other and opened by the person alone. 0 in the tree: the builds kept for the
 *  devices set it to 1.
 *
 *  What came before it, through ESP-SR's all-in-one front end (2026-12-22,
 *  COMPANION_QUALITY.md § K and § L), the front end fed alone at its real pace, as a share of a
 *  core: the canceller with the half duplex's noise suppression and gain, 58.6 % (played: its
 *  feeding took the whole of its period beside the face); the canceller and the gain, 38.5 %;
 *  the canceller alone, as the reference products set it, 36.0 %, the one kept. That front end
 *  kept 31 KB of each session's memory and is no longer linked. */
#define VOICE_FULL_DUPLEX_TRIAL 0
/** A trial's session may be short: the feeding says where it stands this often, and the app its
 *  display's and its memory's figures (the census: APP_CENSUS_SESSION_EVERY_MS). */
#define VOICE_TRIAL_REPORT_EVERY_MS 5000
#define APP_TRIAL_STATS_PERIOD_MS 10000
/** The echo canceller's filter, as its cost was measured (livekit_trial/aec_cost_probe.c). */
#define VOICE_DUPLEX_AEC_FILTER_LENGTH 4
/** The task that reads the codec and runs the front end's stages (voice_capture.c): the noise
 *  suppression and the gain took 25-26 % of core 0 on the room's sound, 4-6 % on the gate's
 *  silence (the load probe, 2026-12-17, through the all-in-one front end); with the echo
 *  cancelling in that same task it fell behind (the first billed session's trace). On core 0;
 *  the Opus encoder on core 1 below the display (VOICE_SDK_ENCODER_*). A 4 KB stack overflowed
 *  (measured).
 *
 *  A session that leaves the microphone open (voice_capture_keeps_open: the trial's build, on a
 *  board that can) has its feeding carry the canceller: beside the network and the decoder it
 *  fell behind (2026-12-16/17), so it goes beside the eyes, below them, and the encoder takes
 *  its place on core 0 (by the shares measured: the study's § 7). Chosen when a session starts,
 *  by what that session does: the same firmware on a board with no speaker's signal keeps the
 *  half duplex where it has always run. */
#define VOICE_FEED_STACK_BYTES (12 * 1024)
#define VOICE_FEED_PRIORITY 8
#define VOICE_FEED_CORE 0
#define VOICE_FEED_OPEN_PRIORITY 5
#define VOICE_FEED_OPEN_CORE 1
/** A feeding that finds the microphone's data already waiting this many times in a row is behind:
 *  it yields a tick, so that no task below it ever starves (its audio may glitch; the device
 *  never stops). A read that waited at least VOICE_FEED_WAITED_US was not behind. */
#define VOICE_FEED_BEHIND_CHUNKS 8
#define VOICE_FEED_WAITED_US 1000
/** The microphone's first instants are its codec's own start, not the room: up to -4 dBFS where the
 *  room lay at -55, over within 250 ms (the 1.75C, 32 openings, 2026-12-26). They go as silence:
 *  sent, they were the first thing a voice heard, and the loudest the session told LIA of. */
#define VOICE_MIC_SETTLE_MS 300
/** How long a read waits for the front end's output before it asks whether the feeding still
 *  runs, and how long a stop waits for the feeding to end (it ends within a chunk). */
#define VOICE_FETCH_WAIT_MS 100
/** How much of the front end's output may wait for the reader (voice_capture.c): a reader that
 *  falls further behind loses the newest chunks, the feeding never waits for it. Two seconds:
 *  a network stall held the encoder for 1.6 s in a session (2026-12-22), and a ring of 320 ms
 *  lost 51 chunks to it. */
#define VOICE_READY_MS 2000
#define VOICE_STOP_WAIT_MS 1000

/** The link's task (its stack in PSRAM: it only drives the SDK), its tick, its queue. */
#define VOICE_LINK_STACK_BYTES 8192
#define VOICE_LINK_PRIORITY 5
#define VOICE_LINK_CORE 0
#define VOICE_LINK_TICK_MS 100
#define VOICE_LINK_QUEUE_DEPTH 32
/** ... of which a socket's messages leave these to what the application asks (a lookup's answer,
 *  a fresh credential): a provider that sends faster than the link reads waits. */
#define VOICE_LINK_QUEUE_KEPT 8
/** The agent's protocol: activity every 2 s while a room is held (LIA's browser,
 *  FISHAUDIO_ACTIVITY_INTERVAL_MS); an agent absent this long after the room is joined, or a
 *  room not joined this long, ends the session as lost; a hang-up has this long to leave. */
#define VOICE_ACTIVITY_MS 2000
#define VOICE_AGENT_WAIT_MS 15000
#define VOICE_CONNECT_WAIT_MS 30000
#define VOICE_HANGUP_GRACE_MS 300
/** Closing a room is asynchronous (livekit.h): its engine stops the peers' tasks and closes their
 *  connections in its own task, then says the room is disconnected. The room is destroyed only
 *  then, or after this long at most (the bound VOICE_LINK_BUSY_MAX_MS stays well beyond), its
 *  state read this often. Destroyed before, the peers were freed while their tasks still ran: the
 *  device crashed at the end of every session (17/12). */
#define VOICE_ROOM_CLOSE_WAIT_MS 4000
#define VOICE_ROOM_CLOSE_POLL_MS 10
/** The agent's voice level counts while frames keep coming: none played this long, it is
 *  silence (a stream may stop sending in its pauses, and a level must never stay frozen). */
#define VOICE_LEVEL_FRESH_MS 300
/** Words transcribed, either side, are told at most this often: someone speaks. */
#define VOICE_WORDS_EVERY_MS 1000

/** A WebSocket wire (design 2026-12-17): its socket's URL (Gemini's carries its token, an
 *  ElevenLabs signed URL its signature) and subprotocol at most; the largest frame it reads (a
 *  piece of the voice, a setup echoed back: 60 tools are about 51 KB) and writes (a setup sent
 *  whole, a lookup's answer escaped twice). In PSRAM. */
#define VOICE_WS_URL_MAX 2048
#define VOICE_WS_SUBPROTOCOL_MAX 1024
#define VOICE_WS_FRAME_MAX (256 * 1024)
#define VOICE_WS_SEND_MAX (128 * 1024)
/** A microphone chunk as a frame: 40 ms at 24 kHz is 1920 bytes, 2560 in base64, and its JSON. */
#define VOICE_WS_MIC_FRAME_MAX 4096
/** What a voice asks of the network (voice_link/voice_need.h). A WebSocket one: its microphone's
 *  chunks in base64, and what goes around each (the message's own words, the WebSocket's, TLS's,
 *  TCP's and IP's headers). An agent's room sends about 7 KB/s, in some fifty small packets a
 *  second: each costs a weak network almost as much air as a large one, and is of no use late, so
 *  it asks three times that. */
#define VOICE_NEED_WRAP_BYTES 200
#define VOICE_NEED_ROOM_BYTES_PER_S 24000
/** A session's resumption handle at most (Gemini's), and how long after the provider's announced
 *  close (or an unannounced one) a resumable session waits for its fresh credential and new
 *  connection. */
#define VOICE_WS_HANDLE_MAX 512
#define VOICE_WS_RECONNECT_WAIT_MS 15000
/** Reconnections in a row before a resumable session ends as `resumption_failed`, counted again
 *  from each connection ready: the browser's LIVE_RECONNECT_ATTEMPTS (apps/web/src/lib). */
#define VOICE_WS_RECONNECT_ATTEMPTS 3
/** The socket's task (port/voice_socket.c), what it reads or writes at a time (a TLS record at
 *  most: CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN), the upgrade's request or answer at most, and how
 *  soon it looks again when nothing moved: what waits to leave waits no longer for it. */
#define VOICE_WS_TASK_STACK_BYTES 8192
#define VOICE_WS_TASK_PRIORITY 5
#define VOICE_WS_TASK_CORE 0
#define VOICE_WS_PIECE_BYTES 4096
#define VOICE_WS_OPENING_MAX (16 * 1024)
#define VOICE_WS_POLL_MS 10
/** An opening has this long, the provider's name to the upgrade's answer (the link gives up a
 *  little later one whose name is still being looked for, which nothing cuts short); what fails
 *  at once, before anything is said to the provider, is tried again after a pause while the
 *  opening is young. */
#define VOICE_WS_OPEN_WAIT_MS 15000
#define VOICE_WS_OPEN_GIVE_UP_MS (VOICE_WS_OPEN_WAIT_MS + 1000)
#define VOICE_WS_OPEN_AGAIN_MS 5000
#define VOICE_WS_OPEN_PAUSE_MS 500
/** A network that moves nothing for this long while something waits to leave is said on the
 *  screen (« Patiente un peu… »): on a good link the stack has sent it again twice by then, to no
 *  avail (NET_TCP_TICK_MS). The connection is given up once it has lasted VOICE_WS_STALL_MS, or
 *  once the rest of a frame begun has been owed as long: a network gone nine seconds is outlived
 *  whatever the link's first wait, one gone eighteen on a good link. */
#define VOICE_WS_SLOW_MS 3000
#define VOICE_WS_STALL_MS 20000
/** What may wait to leave, so that a network that stalls costs nothing it gives back in time: the
 *  microphone's chunks, 4 s of them at 24 kHz (the ones after are lost, and counted), then what
 *  the link itself sends; in PSRAM, this many frames at most. */
#define VOICE_WS_MIC_BACKLOG_BYTES (256 * 1024)
#define VOICE_WS_BACKLOG_BYTES (512 * 1024)
#define VOICE_WS_OUT_FRAMES 256
/** How long the provider's own goodbye is waited for (ElevenLabs states its bill once it is said:
 *  the browser waits 2 s), then the connection's end. */
#define VOICE_WS_CLOSE_WAIT_MS 2000
#define VOICE_WS_HANG_UP_WAIT_MS 300
/** A WebSocket wire's voice: a provider sends faster than it speaks, so what arrives ahead is
 *  queued in PSRAM, this much at most, and handed to the renderer by a task of its own. The rest
 *  waits at the provider's (wire_ws.c, told), its pings behind it: the queue is sized so that an
 *  answer of a minute seldom comes to that (some 44 s ahead at 24 kHz, 65 s at 16 kHz). It was
 *  half of it until 2026-12-25, and lost what came beyond: on the emulator's bench, an answer of
 *  forty seconds sent at once was heard for thirty. */
#define VOICE_PLAY_RING_BYTES (2 * 1024 * 1024)
/** It is taken in by steps of this much, one more each time the core has run out of other work
 *  (voice_link/read_ahead.h). Measured 2026-12-26 on the 1.75C: an answer of 75 s sent at once,
 *  taken as it came, came five times as fast as it is heard, held core 0 beyond the hardware
 *  watchdog's 8 s until the queue was full, and the device restarted. Not less: a cut of the
 *  provider's own comes behind what it had sent, and taken in pieces of 20 ms, one at each rest,
 *  an answer cut went on for 8 s. */
#define VOICE_AHEAD_MS 500
#define VOICE_PLAY_STACK_BYTES 4096
/** The voice reaches the renderer in whole blocks of this long, converted to the speaker's rate
 *  by the player (as LiveKit's 20 ms frames do): the converter is fed one size, as its own tests
 *  feed it, never the size a piece happened to arrive in. Measured at boot 2026-12-17: fed pieces
 *  of any size, 24 to 16 kHz, the converter wrote past the room it announces in a quarter of the
 *  calls (up to 1827 samples: the renderer's buffer, every crash of the 24 kHz voices); fed one
 *  size, never. A rate whose block is not a whole number of samples is refused; the fastest a
 *  provider may speak at. */
#define VOICE_PLAY_BLOCK_MS 20
#define VOICE_PLAY_RATE_MAX 48000
/** Room left past what the converter announces for a block. */
#define VOICE_PLAY_OUT_MARGIN_SAMPLES 64
/** As the page's player does (apps/web/src/lib/live/pcm-player.ts): a run of voice starts once
 *  this much is queued ahead (a provider that speaks just in time, Fish Audio's Realtime, has its
 *  jitter ridden out), or once nothing came for VOICE_PLAY_TAIL_MS (a short answer); each run
 *  fades in, and a part block completed with silence (the speaker about to run out, or the voice
 *  over) fades out, over VOICE_PLAY_FADE_MS: never a step the speaker clicks at. */
#define VOICE_PLAY_PREFILL_MS 120
#define VOICE_PLAY_TAIL_MS 200
#define VOICE_PLAY_FADE_MS 2
#define VOICE_PLAY_PRIORITY 10
#define VOICE_PLAY_CORE 0
/** A WebSocket wire's microphone: read 40 ms at a time from the front end, converted to the
 *  wire's rate, written and sent by a task of its own; on core 1 in the Opus encoder's place
 *  (no Opus on these wires), below the display. Its stop is waited for this long. */
#define VOICE_PUMP_CHUNK_MS 40
#define VOICE_PUMP_STACK_BYTES 6144
#define VOICE_PUMP_PRIORITY 5
#define VOICE_PUMP_CORE 1
#define VOICE_PUMP_STOP_WAIT_MS 1000
/** Half duplex (voice_link/turn_gate.h). A frame of the agent's voice at VOICE_TURN_VOICE_DBFS or
 *  louder closes the microphone, from the moment it is handed to the speaker (before it sounds),
 *  until VOICE_TURN_TAIL_MS after the last one: the speaker's DMA (6 x 240 frames: 90 ms at most),
 *  the frame (20 ms), the room's echo (~150 ms to fall below the person's voice) and the
 *  microphone's chunk (32 ms) fit in it; the pauses between words are shorter.
 *
 *  A touch while it speaks cuts its answer short: the voice heard until VOICE_TURN_GUARD_MS after
 *  the touch is that answer still arriving (the cut on its way to the agent, its audio already
 *  sent: the agent cannot answer the person sooner, it has not heard them yet), and is played as
 *  silence until it ends, VOICE_TURN_MUTE_MAX_MS at most (an agent that never stops is heard). */
#define VOICE_TURN_VOICE_DBFS (-55.0f)
#define VOICE_TURN_TAIL_MS 400
#define VOICE_TURN_GUARD_MS 1500
#define VOICE_TURN_MUTE_MAX_MS 4000
/** "Audio ready" is retried while the data channel is not open yet (measured 2026-12-16: it
 *  opened after the room said connected). */
#define VOICE_AUDIO_READY_TRIES 30
/** The person's volume (0-100 %) mapped onto the codec's (0-100, -50 to 0 dB, to which the driver
 *  adds 3.6 dB for an amplifier fed with 5 V): 93 puts the DAC at 0 dB, its loudest without a
 *  gain on the voice's own peaks (the owner, 17/12: « le son à 100 % n'est pas assez fort »).
 *  It was 70 in full duplex, where the speaker's echo clipped the microphone's analog input (T9);
 *  in half duplex that echo is turned to silence before the front end. Louder, the room's echo
 *  also lasts longer after the agent's last word: a session tells whether VOICE_TURN_TAIL_MS
 *  still covers it (the agent would hear its own last words). 0 % mutes. */
#define VOICE_VOLUME_CODEC_MIN 35
#define VOICE_VOLUME_CODEC_MAX 93
/** The renderer's buffers (the SDK's example values): compressed, then decoded. */
#define VOICE_RENDER_RAW_FIFO_BYTES (8 * 4096)
#define VOICE_RENDER_FIFO_BYTES (100 * 1024)
/** 1: the agent's voice is decoded at the speaker's rate, in mono (voice_link/voice_media.h); 0:
 *  at the stream's negotiated 48 kHz stereo, then converted to the speaker's 16 kHz by the
 *  renderer (the SDK's way). Session 4 (2026-12-17): eight seconds into the agent's voice the
 *  microphone's encoding fell behind on core 0, beside the decoding, the conversion and the
 *  network, and the watchdog restarted the device. The load probe (2026-12-17, a 64 kbit/s
 *  stereo stream): the decoder took 15-16 % of core 0 instead of 22 % while the agent speaks,
 *  19 % instead of 26 % with the person's voice beside it. */
#define VOICE_DECODE_AT_SPEAKER_RATE 1
/** Where the SDK's audio threads run: on core 0 (the network, the decoder), but the Opus encoder,
 *  on core 1 below the display. Measured 2026-12-16/17: with the SDK's own placement the eyes
 *  missed 26 to 117 frames a minute and froze 730 ms at the joining; the encoder beside the echo
 *  cancelling starved core 1, beside the decoder and the network core 0. With no echo cancelling,
 *  the load probe (2026-12-17, no network): core 1, the eyes 9-10 % and the encoder 22-34 % (the
 *  gate's silence, the room), a synthetic voice's encoding 46-50 % on top (two encoders: 82-90 %
 *  busy, nothing late); core 0, 33-42 % busy whatever the phase (the decoder 15-19 %, the feeding
 *  25 % on a voice), ~60 % by addition for an answer cut while the person speaks; the network
 *  comes on top of core 0's. The probe with one encoder, as a session runs (2026-12-18, the eyes
 *  of that day): core 1 55-73 % busy, the eyes 21-31 %, the encoder 44-48 % on a voice and 22 %
 *  on the gate's silence, nothing late. */
/** The microphone's encoder (Opus, 20 ms frames, complexity 0: the SDK's pipeline, the library's
 *  defaults). Measured setting by setting on the 1.75C (2026-12-22, livekit_trial/
 *  opus_cost_probe.c, COMPANION_QUALITY.md § J): in the library's voice mode a frame of a voice
 *  takes 8.0 to 8.6 ms of its 20 (40 to 43 % of a core) at 24 to 64 kbit/s, and 3.7 to 4.0 ms on
 *  silence (19 %); in Opus's low-delay mode 2.5 to 2.7 ms (13 %) and 1.6 to 1.8 ms (8 to 9 %),
 *  at the same rate on the wire. Where the encoder's stack lies (PSRAM or internal memory)
 *  changes nothing, and it uses 24 664 bytes of its 40 960. 1: the pipeline's encoder is opened
 *  in the low-delay mode (voice_media.c); 0: as the SDK opens it. */
#define VOICE_ENCODER_LOW_DELAY 1
#define VOICE_ENCODER_BITRATE 32000
#define VOICE_SDK_AUDIO_CORE 0
#define VOICE_SDK_ENCODER_CORE 1
/* With the microphone left open the feeding, with the canceller, takes core 1 (VOICE_FEED_OPEN_*):
 * the encoder goes where the feeding was. */
#define VOICE_SDK_ENCODER_OPEN_CORE 0
#define VOICE_SDK_ENCODER_PRIORITY 5

/* ---------------------------------------------------------------------------------------------
 * Application
 * ------------------------------------------------------------------------------------------- */

/** Before a restart the eyes say goodbye and the panel fades to dark; the restart waits at most
 *  this long for it. */
#define APP_RESTART_FADE_MAX_MS 3000

/** The log names the device's posture (lying flat, standing on an edge) once one axis of the
 *  screen carries this much of gravity, in g. */
#define APP_POSTURE_LOG_G 0.8f

/** How often the main task looks at the time of day and at the network. */
#define APP_TICK_MS 1000
/** At start, « Initialisation… » is said until the Wi-Fi is joined and LIA answers (the owner's
 *  word, 2026-12-17), this long at most (beyond it the status card says what is missing, and
 *  the button says why). */
#define APP_START_NOTICE_MAX_MS 90000

/* --- Resilience (spec § 6.10) ---------------------------------------------------------------- */

/** Crashes in a row, each within this long of its start, that start the device in its safe mode
 *  (no network, no audio, the eyes alive). A session's first minute is within the window: a
 *  firmware that crashes at each session ends in the safe mode rather than in a loop. */
#define SYS_EARLY_CRASHES_FOR_SAFE_MODE 3
#define SYS_EARLY_CRASH_WINDOW_MS (2 * 60 * 1000)
/** Tasks that may block beyond the hardware watchdog (CONFIG_ESP_TASK_WDT_TIMEOUT_S) are watched
 *  by their work instead (sys/busy_watch): a call to LIA has its own bound (one call, or a lookup
 *  as long as LIA lets it run) plus this margin (a name's resolution, a handshake); one turn of
 *  the voice link's task (a room's closing, the microphone's stop) this long at most. */
#define SYS_BUSY_MARGIN_MS 30000
#define VOICE_LINK_BUSY_MAX_MS 30000

/** Upkeep (sys/upkeep): the restarts the device makes on its own, at rest, read every
 *  UPKEEP_READ_PERIOD_MS; quiet (no farewell, no « Starting up… »: the eyes come back as the hour
 *  wants them).
 *  Memory, measured 2026-12-19 by the census (sys/memory_census.h) around two Fish agent
 *  sessions: at rest after a start, 88 KB of internal RAM free, 37 KB of it in one piece; after a
 *  session, 85 KB and 31 KB. A session's lowest is UPKEEP_SESSION_NEED_BYTES under the level it
 *  starts from (the first one's, which keeps 3 KB for good; the second needed 41 KB). The floor of
 *  all that is free is that need over the internal reserve (CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL,
 *  UPKEEP_INTERNAL_RESERVE_BYTES): from it a session still finds the reserve's worth free at its
 *  lowest (it found 43 KB); lower than that is not measured, and the device restarts at rest
 *  instead. A session also takes task stacks, each in one piece, the largest the LiveKit SDK's
 *  engine's: the floor of the largest piece is twice that (held in wire_fish_agent.c, where the
 *  SDK's setting is known). UPKEEP_LOW_READINGS readings in a row at rest
 *  under either floor restart the device, never sooner than UPKEEP_MEMORY_AFTER_MS after a start
 *  (a floor set wrong restarts it at most that often, and the log says so). Not measured yet: the
 *  level at which an opening fails (quality plan, R4). */
#define UPKEEP_READ_PERIOD_MS 10000
#define UPKEEP_SESSION_NEED_BYTES 45320u
#define UPKEEP_INTERNAL_RESERVE_BYTES (32u * 1024u)
#define UPKEEP_INTERNAL_FREE_FLOOR_BYTES (UPKEEP_SESSION_NEED_BYTES + UPKEEP_INTERNAL_RESERVE_BYTES)
#define UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES (16u * 1024u)
#define UPKEEP_LOW_READINGS 3
#define UPKEEP_MEMORY_AFTER_MS (30LL * 60 * 1000)
/** The maintenance restart: once a night at this local time (minutes after midnight) or, the
 *  device busy then, as soon as it rests within the window; never within UPKEEP_NIGHT_AFTER_MS of
 *  a start (a device started at night is not restarted the same night, nor twice). */
#define UPKEEP_NIGHT_MINUTE (4 * 60)
#define UPKEEP_NIGHT_WINDOW_MINUTES 120
#define UPKEEP_NIGHT_AFTER_MS (6LL * 60 * 60 * 1000)

/* --- The bond: what the device remembers of its days with the person (sys/bond.h) ------------ */

/** A day begins at this local hour: someone up at one in the morning is of the evening before. */
#define BOND_DAY_STARTS_HOUR 4
/** Days on which the person came for the face to know them fully (three weeks). */
#define BOND_DAYS_TO_KNOW 21
/** A day without the person is nothing; beyond, the face misses them, fully after this many
 *  days away. */
#define BOND_MISSED_FROM_DAYS 1
#define BOND_MISSED_FULL_DAYS 6
/** Back after this many days away or more: a reunion, not a hello. */
#define BOND_REUNION_DAYS 3
/** A surprise a day at most, once they have known each other for this many days, with one
 *  chance in BOND_SURPRISE_ODDS each time it is asked (APP_BOND_SURPRISE_EVERY_MS). */
#define BOND_SURPRISE_FROM_DAYS 3
#define BOND_SURPRISE_ODDS 8
/** The day's surprise is asked this often, while the face is at rest and the person was about
 *  not less than APP_BOND_SURPRISE_AFTER_MS ago (it does not cut in on what they are doing) nor
 *  more than APP_BOND_SURPRISE_WITHIN_MS ago (a surprise is for someone): about one chance in
 *  two each time they come and stay. */
#define APP_BOND_SURPRISE_EVERY_MS 60000
#define APP_BOND_SURPRISE_AFTER_MS 20000
#define APP_BOND_SURPRISE_WITHIN_MS (5 * 60 * 1000)
/** The bond's facts go to the flash when they change, this far apart at most. They change twice
 *  a day (the first visit, the surprise): the bound is for a clock gone wrong, which would
 *  otherwise wear the flash. */
#define APP_BOND_FLASH_EVERY_MS (60LL * 60 * 1000)
/** Nothing touched, moved or pressed for this long: nobody near the device is interrupted. */
#define UPKEEP_QUIET_MS (5LL * 60 * 1000)

/** At night hours, a touch, a move or a button wakes the eyes for this long. */
#define APP_NIGHT_AWAKE_MS 60000

/** 1: once LIA answered the check, the device opens a Live session on its door and ends it at
 *  once, nobody joining it (a provider bills no session nobody joined; LIA may still bring the
 *  person's agent up to date first). Proves the door on a device; 0 in use. */
#define APP_LIA_DOOR_PROBE 0

/** 1: after start, the voice's codec is measured (plan T9, livekit_trial): its two record
 *  channels in silence, under a quiet one-second tone, then short bursts at a rising volume
 *  until the microphone saturates. Free: nothing leaves the device; 0 in use. */
#define APP_T9_AUDIO_PROBE 0

/** 1: once LIA answered the check, APP_T9_JOIN_CYCLES sessions are opened on the door, their
 *  room joined and held APP_T9_JOIN_HOLD_S seconds each (plan T9, livekit_trial). BILLED: a
 *  joined session runs on the person's own key, by the minute; switched on only for a run the
 *  owner agreed, 0 in use. */
#define APP_T9_JOIN_PROBE 0

/** 1: after start, the echo cancelling is measured (plan T9, livekit_trial): a speech-like
 *  signal at two volumes, then the person speaking alone and over it (the green dot asks).
 *  Free: nothing leaves the device; 0 in use. */
#define APP_T9_AEC_PROBE 0

/** 1: after start, the microphone is looked for (plan T9, livekit_trial): the speaker's signal
 *  with its amplifier on then off, then each codec input while the person speaks (the green dot
 *  asks) and in silence. Free: nothing leaves the device; 0 in use. */
#define APP_T9_MIC_PROBE 0

/** 1: after start, the voice's capture source (voice_link) is measured (plan T10, step 3):
 *  silence, the person at 25 cm then 1 m (the green dot asks), the echo of volume 70, the
 *  person over it. Free: nothing leaves the device; 0 in use. */
#define APP_T10_CAPTURE_PROBE 0

/** 1: after start, the voice link is made (media, the SDK's threads placed), no session: its
 *  memory and the eyes' frames beside it (plan T10, step 4). Free and silent; 0 in use. */
#define APP_T10_LINK_INIT_PROBE 0

/** 1: the BOOT button opens and closes a real Live direct session (companion_app: LIA's door,
 *  the agent's room, the eyes following the conversation), half duplex (voice_link/turn_gate.h):
 *  a touch on the screen takes the turn. BILLED by the minute on the person's own key once a room
 *  is joined. 0: the button only toggles the dot, the voice not made (the development probes that
 *  make the media or drive the door need it). */
#define APP_VOICE_ENABLED 1

/** 1: the device aborts on purpose this long after each start in the normal mode, to prove the
 *  crash guard on the device (three crashes, then the safe mode). Silent, nothing billed. */
#define APP_T12_CRASH_PROBE 0
#define APP_T12_CRASH_AFTER_MS 5000
/** 1: a watched piece of work that never ends, due in 3 s, in the normal mode: the busy watch must
 *  restart the device naming it. Silent, nothing billed. */
#define APP_T12_STUCK_PROBE 0
/** 1: after start, the voice's load is measured (plan T12, livekit_trial): a session's media run
 *  without a room, in four phases of 30 s, each core's largest tasks logged after each. Silent (the
 *  codec muted and checked first) and free: nothing leaves the device; 0 in use. */
#define APP_T12_LOAD_PROBE 0
#if APP_T12_LOAD_PROBE && (APP_VOICE_ENABLED || APP_T10_LINK_INIT_PROBE || APP_T9_AUDIO_PROBE || \
                           APP_T9_AEC_PROBE || APP_T9_MIC_PROBE || APP_T10_CAPTURE_PROBE)
#error "the load probe makes the voice's media and drives the codec: alone"
#endif
/** 1: after start, what each mode of the echo canceller costs is measured (full duplex study,
 *  2026-12-22, livekit_trial/aec_cost_probe.c): synthetic signals fed at their real pace on each
 *  core, the face living. Silent (no codec opened) and free: nothing leaves the device; 0 in
 *  use. */
#define APP_E0_AEC_COST_PROBE 0
#if APP_E0_AEC_COST_PROBE && APP_T12_LOAD_PROBE
#error "the echo cost probe and the load probe each take the census: one at a time"
#endif
/** 1: the sound bench of the full duplex study (step E1, livekit_trial/echo_bench.c), on the
 *  1.75C: its microphones' converter also reads the speaker's own signal (board/port/audio.c).
 *  At start, in silence (the amplifier held off): which place of a frame is which input, the
 *  speaker's signal at each volume. Then, once the person pressed BOOT, WITH SOUND (BOOT held
 *  ends it): the speaker's echo at each volume, what each mode of the echo canceller leaves of
 *  it, the person over it (the screen says when to speak), and what a voice detector makes of
 *  both. 2: its rehearsal, the same parts run at once with the amplifier held off: every part's
 *  code, no sound, nobody needed. 3: step E1b, three and a half minutes: the person's voice
 *  through the mode that also suppresses what is left of the echo, then two minutes of echo
 *  alone under it. In these builds the voice is off: no listening, BOOT belongs to the bench
 *  and a knock says « Banc de mesure ». Nothing leaves the device, nothing is billed; 0 in
 *  use. */
#define APP_E1_ECHO_PROBE 0
#if APP_E1_ECHO_PROBE && (APP_VOICE_ENABLED || APP_T12_LOAD_PROBE || APP_E0_AEC_COST_PROBE || \
                          APP_T9_AUDIO_PROBE || APP_T9_AEC_PROBE || APP_T9_MIC_PROBE || \
                          APP_T10_CAPTURE_PROBE || APP_T10_LINK_INIT_PROBE)
#error "the sound bench opens the codecs itself: alone, the voice not made"
#endif
#if VOICE_FULL_DUPLEX_TRIAL && APP_E1_ECHO_PROBE
#error "the full-duplex trial is a voice session's: the sound bench opens the codecs itself"
#endif
/** 1: after start, what the voice's Opus encoder costs is measured, setting by setting (full
 *  duplex study, 2026-12-22, livekit_trial/opus_cost_probe.c): a voice, a faint noise and silence
 *  encoded one frame after the other on core 0, on a stack in PSRAM (where a session's encoder
 *  runs) then in internal memory, the face living. Some four minutes. Silent (no codec opened)
 *  and free: nothing leaves the device. The voice is off in that build: no listening, BOOT only
 *  turns the dot. 0 in use. */
#define APP_E3_OPUS_COST_PROBE 0
#if APP_E3_OPUS_COST_PROBE && (APP_VOICE_ENABLED || APP_T12_LOAD_PROBE || APP_E0_AEC_COST_PROBE || \
                               APP_E1_ECHO_PROBE)
#error "the encoder cost probe measures elapsed time on a free core: alone, the voice not made"
#endif
/** 1: after start, what the microphone's front end costs with its echo canceller is measured,
 *  setting by setting (full duplex study, 2026-12-22, livekit_trial/afe_cost_probe.c): the front
 *  end a session makes, fed synthetic frames at their real pace, on core 0 then on the face's core
 *  under the face held at its slow rate. Some four minutes. Silent (no codec opened) and free:
 *  nothing leaves the device. The voice is off in that build: no listening, BOOT only turns the
 *  dot. 0 in use. */
#define APP_E4_AFE_COST_PROBE 0
#if APP_E4_AFE_COST_PROBE && (APP_VOICE_ENABLED || APP_T12_LOAD_PROBE || APP_E0_AEC_COST_PROBE || \
                              APP_E1_ECHO_PROBE || APP_E3_OPUS_COST_PROBE)
#error "the front end cost probe takes the census and a free core: alone, the voice not made"
#endif
/** 1: after start, the microphone's capture is started and stopped several times in a row, as as
 *  many sessions would, and the memory counted around each
 *  (livekit_trial/capture_cycle_probe.c): what a session takes must come back when it ends. Its
 *  last line is the verdict. Half a minute. Silent (the record device is opened, nothing plays)
 *  and free: nothing leaves the device. The voice is off in that build; with
 *  VOICE_FULL_DUPLEX_TRIAL the microphone is the one left open. 0 in use. */
#define APP_E7_CAPTURE_CYCLE_PROBE 0
#if APP_E7_CAPTURE_CYCLE_PROBE && (APP_VOICE_ENABLED || APP_T12_LOAD_PROBE || \
                                   APP_E0_AEC_COST_PROBE || APP_E1_ECHO_PROBE || \
                                   APP_E3_OPUS_COST_PROBE || APP_E4_AFE_COST_PROBE)
#error "the capture cycle probe opens the record device: alone, the voice not made"
#endif
/** 1: after start, what the microphone's front end gives with its stages called one by one is
 *  compared, sample by sample, with ESP-SR's all-in-one front end on the same synthetic frames
 *  (livekit_trial/front_end_compare_probe.c): the half duplex on each board's frames, the
 *  microphone left open on the frames that carry the speaker's own signal. A minute. Silent (no
 *  codec opened) and free: nothing leaves the device. The voice is off in that build, the only
 *  one that links the all-in-one front end. 0 in use. */
#define APP_E6_FRONT_END_COMPARE_PROBE 0
#if APP_E6_FRONT_END_COMPARE_PROBE && (APP_VOICE_ENABLED || APP_T12_LOAD_PROBE || \
                                       APP_E0_AEC_COST_PROBE || APP_E1_ECHO_PROBE || \
                                       APP_E3_OPUS_COST_PROBE || APP_E4_AFE_COST_PROBE || \
                                       APP_E7_CAPTURE_CYCLE_PROBE)
#error "the front end comparison runs alone, the voice not made"
#endif
/* The microphone left open is a voice session's: the voice made, or one of the two silent benches
 * that start the capture themselves. */
#if VOICE_FULL_DUPLEX_TRIAL && !APP_VOICE_ENABLED && !APP_E7_CAPTURE_CYCLE_PROBE && \
    !APP_T12_LOAD_PROBE
#error "the full-duplex trial is a voice session's: the voice made, or a bench of the capture"
#endif
#if VOICE_FULL_DUPLEX_TRIAL != 0 && VOICE_FULL_DUPLEX_TRIAL != 1
#error "the full-duplex trial is 0 (half duplex) or 1 (the microphone left open)"
#endif
/** 1: once its power manager is found (or not), the board reads every chip of its bus in turn
 *  without a pause, for good, and starts nothing else (board.c, the panel stays dark): the bench
 *  of a restart that cuts an exchange, tools/restart_cut.py, restarts it in the middle of a
 *  reading and reads whether the start that follows found its power manager. Silent, nothing
 *  billed; 0 in use. */
#define APP_BUS_CUT_PROBE 0
/** 1: the battery's journal (sys/battery_journal.h) believes the device runs on its cell and notes
 *  a line at every reading, one a second: on USB, where the log is read, the bench of what only
 *  the battery writes (the lines, the ring going round, the flash's pages cleared, what a write
 *  costs the drawing and the main task's stack). Its lines stay in the journal under their run's
 *  number. The sleep's rule believes it as well (sys/sleep_rule.h): the face at its slow rate
 *  while the eyes sleep, and what the rule says logged; the processor itself is not let try, a
 *  try on USB being enough to lose the console's link. Silent, nothing billed; 0 in use. */
#define APP_BATTERY_JOURNAL_PROBE 0
/** How often each core's largest tasks are logged (sys/cpu_census_log.h): once a minute, more
 *  often while a session is under way (what can starve the device; sessions 1-4 failed within a
 *  minute). */
#define APP_CENSUS_EVERY_MS 60000
#if VOICE_FULL_DUPLEX_TRIAL
#define APP_CENSUS_SESSION_EVERY_MS 5000 /* a trial's session may be short: every window counts */
#else
#define APP_CENSUS_SESSION_EVERY_MS 15000
#endif
/** With power management (sdkconfig: CONFIG_PM_ENABLE), the speed the processor slows down to
 *  while both cores rest (sys/power.h): 80 MHz, the lowest still drawn from the PLL. A change of
 *  speed then only changes a divider (at the crystal's 40 MHz, each would also retune the flash's
 *  and the PSRAM's bus with the caches off: ESP-IDF clk_utils.c), and the APB clock stays at its
 *  80 MHz, so the drivers that need it (the Wi-Fi awake, the panel's SPI, the audio port) take it
 *  without a change (pm_impl.c: on the S3, APB_MAX runs the processor at 80 MHz). Datasheet
 *  (ESP32-S3 v2.2, table 5-9): both cores waiting, 22.0 to 36.1 mA at 80 MHz against 32.9 to
 *  47.6 mA at 240 MHz. */
#define APP_POWER_LOW_FREQ_MHZ 80

/*
 * The battery (sys/battery_watch.h, the AXP2101's datasheet). A LiPo cell rests at about 3.7 V
 * half full and 3.4 V nearly empty; a conversation's draw takes 0.1 V or so off it. Read every
 * BATTERY_READ_PERIOD_MS: « battery low » once at the gauge's BATTERY_LOW_PERCENT (again once it
 * was back above BATTERY_REARM_PERCENT, or plugged in); turned off cleanly once the cell stays at
 * or under BATTERY_EMPTY_MV for BATTERY_EMPTY_READINGS readings in a row, before the power manager
 * cuts everything at BATTERY_CUTOFF_MV (its power-off voltage, REG24H: 2.6 to 3.3 V by 0.1, its own
 * default 2.6 V, too deep for a LiPo cell).
 */
#define BATTERY_READ_PERIOD_MS 10000
#define BATTERY_LOW_PERCENT 15
#define BATTERY_REARM_PERCENT 20
#define BATTERY_EMPTY_MV 3350
#define BATTERY_EMPTY_READINGS 3
#define BATTERY_CUTOFF_MV 3000
/**
 * The battery's journal (sys/battery_journal.h; the owner, 2026-12-23, before any work on what
 * the device draws: nothing of it had ever been measured). On the battery, a line of what the
 * gauge says this often, and when what the device does changes, no two such lines closer than
 * the gap (a device that flickers between two states must not wear the flash); at once when the
 * supply changes. This many lines are kept in the flash, the oldest overwritten: at the period
 * alone, half a day. The flash is not written while a conversation runs (clearing a page of it
 * holds every task for tens of milliseconds): this many lines wait for its end, the newest lost
 * beyond (a conversation's first line, three more at the period: half an hour).
 */
#define BATTERY_JOURNAL_PERIOD_MS (10 * 60 * 1000)
#define BATTERY_JOURNAL_MIN_GAP_MS (30 * 1000)
#define BATTERY_JOURNAL_LINES 72
#define BATTERY_JOURNAL_WAITING_LINES 4
/** The power button (PWR, the AXP2101's power key, REG27H): held this long, it turns the device
 *  on (128, 512, 1000 or 2000 ms; « appui long », the owner, 2026-12-21); held this long, the
 *  power manager cuts it whatever the firmware does (4, 6, 8 or 10 s), well after the firmware's
 *  own clean turning off (INPUTS_BUTTON_PWR_LONG_MS). */
#define BATTERY_POWER_ON_PRESS_MS 1000
#define BATTERY_POWER_CUT_PRESS_MS 6000
/** Turning off with a conversation under way: it is ended at LIA first, waited for this long at
 *  most (the device ends a session left open at its next start otherwise). */
#define APP_POWER_OFF_END_WAIT_MS 4000
/** The cut waits for the finger to leave PWR: the power manager turns the device on when its key is
 *  held, and its datasheet does not say whether a press under way when the firmware cuts counts.
 *  A finger left on meets the power manager's own cut first (BATTERY_POWER_CUT_PRESS_MS, the one
 *  its makers built for a finger held on); this bound is for a reading stuck on « pressed ». */
#define APP_POWER_OFF_RELEASE_WAIT_MS 8000
#if APP_POWER_OFF_RELEASE_WAIT_MS <= BATTERY_POWER_CUT_PRESS_MS
#error "the cut waits for PWR longer than the power manager's own cut takes"
#endif
/** Asked to cut, the power manager does it within moments: past this, it did not, and the device
 *  restarts instead. */
#define APP_POWER_OFF_CUT_WAIT_MS 2000

#if APP_VOICE_ENABLED && (APP_LIA_DOOR_PROBE || APP_T9_JOIN_PROBE || APP_T10_LINK_INIT_PROBE)
#error "the voice and a probe both drive the door or the link: one at a time"
#endif
#define APP_T9_JOIN_CYCLES 1
#define APP_T9_JOIN_HOLD_S 60

#if APP_LIA_DOOR_PROBE && APP_T9_JOIN_PROBE
#error "the door probe and the join trial both drive the door: one at a time"
#endif

/** Once the network is up, LIA is checked (its public configuration, twice on one connection):
 *  after the time is known, or after this long without it; in a task of its own. */
#define APP_LIA_CHECK_CLOCK_WAIT_MS 30000
#define APP_LIA_CHECK_STACK_BYTES 8192
#define APP_LIA_CHECK_PRIORITY 3
