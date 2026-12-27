/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/voice_link/src */
/* What the display asks of the device, film by film: the frame the drawing task plays (the face,
 * the listening dot and its clock, what present.h lets wait) run on a panel of the host's, and
 * counted. Two things are held here: what is on the panel is always exactly a frame the engine
 * drew, never further from the face of the moment than present.h says; and no film costs more
 * than its budget, the figure every later change of the face is measured against. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/frame_plan.h"
#include "display_out/layer_clock.h"
#include "display_out/layer_dot.h"
#include "display_out/present.h"
#include "display_out/text.h"
#include "eyes/eyes.h"
#include "scenarios.h"
#include "test.h"

#define W 368
#define H 448
#define FRAME_US 16667u
#define FRAME_MS ((float)FRAME_US / 1000.0f)
#define BAND_PIXELS DISPLAY_BAND_PIXELS
/** The eyes open, the session's clock fades in: counted from then on. */
#define WARM_UP_MS 3000.0f
#define SEED 20261218u

/* What a film cost, a second, and how far the panel was from the face meanwhile. */
typedef struct {
    float seconds;
    long frames;
    long held;         /* frames at which the face's change waited */
    long outlines;     /* eyes worked out */
    long bytes;        /* pixels sent, two bytes each */
    long transfers;    /* bands handed over */
    long wrong;        /* frames at which the panel was not the frame it must show */
    long diverged;     /* frames at which the face was not its witness's */
    float longest_wait_ms;
    int worst_levels;  /* the most a pixel was off the face of the moment while a change waited */
} tally_t;

/* The display as the firmware runs it, on a panel of coverage. */
typedef struct {
    eyes_t eyes;
    layer_dot_t dot;
    layer_clock_t clock;
    present_t present;
    present_occupied_t occupied; /* what its layers occupy: the face keeps out of it */
    film_t film;
    float waiting_ms;
    uint32_t outlines_before;
    uint8_t panel[W * H]; /* what the panel shows of the face */
    tally_t tally;
} display_t;

/* The same film played beside it and drawn whole at every frame: what a fresh frame shows. */
typedef struct {
    eyes_t eyes;
    film_t film;
    uint8_t fresh[W * H];
    uint8_t shown[W * H]; /* the frame the panel must show: the last one the face was told */
} witness_t;

static const eyes_rect_t k_screen = {.x = 0, .y = 0, .w = W, .h = H};
static eyes_sprites_t s_sprites;
static display_t s_display;
static display_t s_every_change; /* a display that lets nothing wait: what the wait saves */
static witness_t s_witness;
static uint8_t s_band[BAND_PIXELS];
static tally_t s_played[FILM_COUNT];
static tally_t s_unheld[FILM_COUNT];

static void start_face(eyes_t *eyes)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, W, H);
    cfg.sprites = &s_sprites;
    eyes_init(eyes, &cfg, SEED);
}

static void start(display_t *display, film_kind_t kind, const present_config_t *present_cfg)
{
    memset(display, 0, sizeof(*display));
    start_face(&display->eyes);
    layer_dot_config_t dot_cfg;
    layer_dot_config_default(&dot_cfg);
    layer_dot_init(&display->dot, &dot_cfg, W, H, DISPLAY_GAMMA);
    layer_clock_config_t clock_cfg;
    layer_clock_config_default(&clock_cfg);
    layer_clock_init(&display->clock, &clock_cfg, &text_font_small, W, H);
    present_init(&display->present, present_cfg);
    film_start(&display->film, kind);
    /* A session shows its green dot and its clock; rest and sleep, the red dot alone. */
    const bool session = kind != FILM_REST && kind != FILM_LIVELY && kind != FILM_ASLEEP;
    layer_dot_set(&display->dot, true, session);
    layer_clock_set(&display->clock, session);
}

static void start_witness(film_kind_t kind)
{
    memset(&s_witness, 0, sizeof(s_witness));
    start_face(&s_witness.eyes);
    film_start(&s_witness.film, kind);
}

/* One rectangle rendered and sent as the firmware does: bands of one transfer each. */
static void send(display_t *display, const eyes_rect_t *rect, bool counted)
{
    for (int done = 0; done < rect->h;) {
        const int lines = frame_plan_band_lines(rect->w, rect->h - done, BAND_PIXELS);
        const eyes_rect_t band = {rect->x, (int16_t)(rect->y + done), rect->w, (int16_t)lines};
        eyes_render_band(&display->eyes, &band, s_band, band.w);
        for (int row = 0; row < band.h; row++) {
            memcpy(display->panel + (band.y + row) * W + band.x, s_band + row * band.w,
                   (size_t)band.w);
        }
        if (counted) {
            display->tally.bytes += (long)band.w * band.h * 2;
            display->tally.transfers++;
        }
        done += lines;
    }
}

/* One frame of the drawing task (display_out.c): what the film brings, the face and its layers
 * advanced, what changed planned (the face told there what is on the panel) and sent. `over` is
 * one more layer's rectangle, redrawn at this frame. Returns whether the panel shows the face of
 * the moment. */
static bool play_frame(display_t *display, float t_ms, bool tight, const eyes_rect_t *over)
{
    const bool counted = t_ms >= WARM_UP_MS;
    film_step(&display->film, &display->eyes, t_ms);
    eyes_update(&display->eyes, FRAME_US);
    layer_dot_update(&display->dot, FRAME_MS);
    layer_clock_update(&display->clock, FRAME_MS, layer_dot_look(&display->dot));
    display->occupied = present_occupied(&display->dot, &display->clock, NULL, H);
    eyes_set_occupied(&display->eyes, display->occupied.top_px, display->occupied.bottom_px);

    eyes_rect_t layers[2 + 2 + 1];
    int layer_rects = layer_clock_dirty(&display->clock, layers);
    layer_rects += layer_dot_dirty(&display->dot, layers + layer_rects);
    if (over != NULL) {
        layers[layer_rects++] = *over;
    }
    eyes_rect_t rects[EYES_MAX_FRAME_RECTS + 2 + 2 + 1];
    const present_frame_t planned = present_frame(&display->present, &display->eyes, false, layers,
                                                  layer_rects, FRAME_MS, tight, rects);
    for (int i = 0; i < planned.count; i++) {
        send(display, &rects[i], counted);
    }
    layer_clock_presented(&display->clock);
    layer_dot_presented(&display->dot);

    const bool current = !planned.face_held;
    display->waiting_ms = current ? 0.0f : display->waiting_ms + FRAME_MS;
    const uint32_t outlines = eyes_outlines_built(&display->eyes);
    if (counted) {
        tally_t *tally = &display->tally;
        tally->frames++;
        tally->held += current ? 0 : 1;
        tally->outlines += (long)(outlines - display->outlines_before);
        tally->longest_wait_ms =
            display->waiting_ms > tally->longest_wait_ms ? display->waiting_ms
                                                         : tally->longest_wait_ms;
    }
    display->outlines_before = outlines;
    return current;
}

/* The witness's frame, and the display's panel checked against it. */
static void check_frame(display_t *display, float t_ms, bool current)
{
    film_step(&s_witness.film, &s_witness.eyes, t_ms);
    eyes_update(&s_witness.eyes, FRAME_US);
    /* The witness has no layer of its own: it keeps out of the display's, from the same frame. */
    eyes_set_occupied(&s_witness.eyes, display->occupied.top_px, display->occupied.bottom_px);
    eyes_render_band(&s_witness.eyes, &k_screen, s_witness.fresh, W);
    eyes_presented(&s_witness.eyes);
    tally_t *tally = &display->tally;
    tally->diverged += memcmp(eyes_pose(&display->eyes), eyes_pose(&s_witness.eyes),
                              sizeof(eyes_pose_t)) != 0
                           ? 1
                           : 0;
    if (current) {
        memcpy(s_witness.shown, s_witness.fresh, sizeof(s_witness.shown));
    } else {
        for (int p = 0; p < W * H; p++) {
            const int off = abs((int)s_witness.fresh[p] - (int)display->panel[p]);
            tally->worst_levels = off > tally->worst_levels ? off : tally->worst_levels;
        }
    }
    tally->wrong += memcmp(display->panel, s_witness.shown, sizeof(s_witness.shown)) != 0 ? 1 : 0;
}

/* A whole film on a display, checked against its witness. */
static tally_t play(display_t *display, film_kind_t kind, float seconds,
                    const present_config_t *present_cfg, bool tight, const eyes_rect_t *over)
{
    start(display, kind, present_cfg);
    start_witness(kind);
    const float until_ms = WARM_UP_MS + seconds * 1000.0f;
    for (float t_ms = 0.0f; t_ms < until_ms; t_ms += FRAME_MS) {
        const bool current = play_frame(display, t_ms, tight, over);
        check_frame(display, t_ms, current);
    }
    display->tally.seconds = seconds;
    return display->tally;
}

static float a_second(long count, const tally_t *tally)
{
    return (float)count / tally->seconds;
}

/* What each film may cost a second: the eyes worked out, the kilobytes sent, the bands handed
 * over; and the least the wait must save of the outlines a display sending every change works
 * out. The ceilings stand a tenth above what the films cost when they were set: a change of the
 * face that makes it cost more is seen here, and its ceiling is raised knowingly or not at all. */
typedef struct {
    float seconds;
    float outlines_max;
    float kilobytes_max;
    float transfers_max;
    float saved_min; /* share of the outlines */
} budget_t;

/* Set on 2026-12-18 (measured: 46.9, 14.1, 50.1, 61.5, 95.0, 47.3, 112.3 and 74.9 outlines a
 * second, against 70.6, 28.4, 81.7, 95.1, 110.5, 76.0, 117.4 and 98.4 sending every change). A
 * lookup's eyes run along lines without a pause: nearly every frame of it is a change one can
 * see, and nothing is promised there. With a mood (the same day), rest in its resting mood
 * measured 49.0 (73.2) under the same ceiling; in the liveliest mood, which blinks, looks and
 * plays more, 56.3 (80.2): a film and a ceiling of its own.
 *
 * The acting (the same day) is seen at rest and costs there: a look that winds up and curves, a
 * blink that pops, lids that trail, two scenes that leave the screen. Rest measures 54.0 (76.3)
 * and its liveliest mood 65.2 (85.9): the two ceilings of rest are raised to a tenth above that.
 * Those of a conversation are not, and may only go down: there the acting adds a wind-up, a
 * curve or a pop to nothing (test_acting), and what it changes of the eyes' shape costs one eye
 * a second at most (51.1, 61.9, 96.0, 47.4, 113.5 and 75.2).
 *
 * A lookup of every family has its film (the same day): the three that had none (searching 73.5,
 * computing 76.0, any other 94.3) and the three new ones (putting in order 85.9, writing to
 * someone 84.1, making 76.5). The new ones were drawn to cost no more than reading does, in
 * eyes worked out, in bytes and in bands: their first drafts, with bigger eyes that never
 * rested, sent up to 2.9 MB a second; these send 2.1 to 2.3.
 *
 * A conversation holds its breath (the owner's decision, 2026-12-22): its films cost less, and
 * their ceilings come down to a tenth above the new costs (the eyes worked out a second:
 * attentive 21.7 where it was 51.1, hearing 49.0 for 61.9, thinking 22.0 for 47.4, speaking
 * 92.7 for 96.0, where the voice moves the face, the whole conversation 66.0 for 75.2). The
 * wait has less slow motion left to hold back there: the least it must save is set anew, a
 * tenth under what it saves (attentive 18 %, thinking 3 %, the lookups 6 to 11 %, the whole
 * conversation 17 %).
 *
 * Ten gags more, and a draw that remembers what it showed (2026-12-25): rest measures 55.2 and
 * its liveliest mood 63.1, under the same ceilings; every film of a conversation costs what it
 * did. A gag has its own ceiling, below. */
static const budget_t k_budgets[FILM_COUNT] = {
    [FILM_REST] = {60.0f, 60.0f, 1445.0f, 186.0f, 0.26f},
    [FILM_LIVELY] = {60.0f, 72.0f, 1660.0f, 210.0f, 0.21f},
    [FILM_ASLEEP] = {30.0f, 16.0f, 60.0f, 47.0f, 0.45f},
    [FILM_ATTENTIVE] = {30.0f, 24.0f, 812.0f, 104.0f, 0.16f},
    [FILM_HEARING] = {30.0f, 54.0f, 1890.0f, 232.0f, 0.29f},
    [FILM_SPEAKING] = {30.0f, 102.0f, 2903.0f, 339.0f, 0.10f},
    [FILM_THINKING] = {30.0f, 25.0f, 665.0f, 105.0f, 0.02f},
    [FILM_READING] = {30.0f, 124.0f, 2634.0f, 293.0f, 0.00f},
    [FILM_EXPLORING] = {30.0f, 67.0f, 1737.0f, 207.0f, 0.08f},
    [FILM_CALCULATING] = {30.0f, 77.0f, 1805.0f, 212.0f, 0.08f},
    [FILM_ORGANIZING] = {30.0f, 86.0f, 2080.0f, 254.0f, 0.05f},
    [FILM_COMMUNICATING] = {30.0f, 79.0f, 1953.0f, 224.0f, 0.05f},
    [FILM_CREATING] = {30.0f, 69.0f, 2034.0f, 240.0f, 0.10f},
    [FILM_WORKING] = {30.0f, 101.0f, 2161.0f, 234.0f, 0.16f},
    [FILM_CONVERSATION] = {44.0f, 73.0f, 2190.0f, 263.0f, 0.15f},
};

static void play_every_film(void)
{
    present_config_t waiting;
    present_config_default(&waiting);
    present_config_t every_change = waiting;
    every_change.threshold_px = 0.0f;
    every_change.tight_threshold_px = 0.0f;
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        const float seconds = k_budgets[kind].seconds;
        s_played[kind] = play(&s_display, (film_kind_t)kind, seconds, &waiting, false, NULL);
        s_unheld[kind] =
            play(&s_every_change, (film_kind_t)kind, seconds, &every_change, false, NULL);
        const tally_t *film = &s_played[kind];
        const tally_t *unheld = &s_unheld[kind];
        printf("     %-12s %5.1f outlines/s (%5.1f sending every change), %6.0f kB/s (%6.0f), "
               "%5.1f bands/s (%5.1f), %2.0f %% of frames held, %d levels off at most\n",
               film_name((film_kind_t)kind), (double)a_second(film->outlines, film),
               (double)a_second(unheld->outlines, unheld),
               (double)(a_second(film->bytes, film) / 1000.0f),
               (double)(a_second(unheld->bytes, unheld) / 1000.0f),
               (double)a_second(film->transfers, film),
               (double)a_second(unheld->transfers, unheld),
               (double)(100.0f * (float)film->held / (float)film->frames), film->worst_levels);
    }
}

static void the_panel_always_shows_a_frame_the_engine_drew(void)
{
    /* While a change waits, the frame last sent, whole: no band of a newer one. Once sent, the
     * frame of the moment, to the pixel. And waiting changes nothing of what the face does. */
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        CHECK(s_played[kind].frames > 1000);
        CHECK(s_played[kind].wrong == 0);
        CHECK(s_played[kind].diverged == 0);
        CHECK(s_unheld[kind].wrong == 0);
        CHECK(s_unheld[kind].held == 0);
    }
}

static void a_change_that_waits_is_small_and_soon_sent(void)
{
    /* A quarter of the way from dark to lit at most, on the engine's own films; and never
     * longer than its bound, to the frame. */
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        CHECK(s_played[kind].worst_levels <= 64);
        CHECK(s_played[kind].longest_wait_ms < (float)DISPLAY_PRESENT_HOLD_MAX_MS + FRAME_MS);
    }
    /* The films do make changes wait: the bounds above bound something. */
    CHECK(s_played[FILM_REST].held > 500);
    CHECK(s_played[FILM_HEARING].held > 100);
    CHECK(s_played[FILM_SPEAKING].held > 100);
}

static void no_film_costs_more_than_its_budget(void)
{
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        const tally_t *film = &s_played[kind];
        const budget_t *budget = &k_budgets[kind];
        CHECK(a_second(film->outlines, film) <= budget->outlines_max);
        CHECK(a_second(film->bytes, film) / 1000.0f <= budget->kilobytes_max);
        CHECK(a_second(film->transfers, film) <= budget->transfers_max);
    }
}

/* One scene played from its first frame to its last over a face at rest. */
static tally_t play_scene(eyes_scene_id_t scene)
{
    present_config_t waiting;
    present_config_default(&waiting);
    start(&s_display, FILM_REST, &waiting);
    start_witness(FILM_REST);
    float t_ms = 0.0f;
    for (; t_ms < WARM_UP_MS; t_ms += FRAME_MS) {
        check_frame(&s_display, t_ms, play_frame(&s_display, t_ms, false, NULL));
    }
    eyes_play_scene(&s_display.eyes, scene);
    eyes_play_scene(&s_witness.eyes, scene);
    eyes_status_t status;
    do {
        check_frame(&s_display, t_ms, play_frame(&s_display, t_ms, false, NULL));
        t_ms += FRAME_MS;
        eyes_get_status(&s_display.eyes, &status);
    } while (status.reaction_scene == scene && t_ms < WARM_UP_MS + 15000.0f);
    s_display.tally.seconds = 0.001f * (t_ms - WARM_UP_MS);
    return s_display.tally;
}

static void no_gag_costs_more_than_a_voice_that_speaks(void)
{
    /* A gag lasts a few seconds and comes once in a while: what it asks of the display is not
     * battery, it is time. The dearest film of a conversation, the face that speaks, is played
     * on the two boards without a late frame: no gag asks more. */
    static const eyes_scene_id_t k_gags[] = {
        EYES_SCENE_TENNIS, EYES_SCENE_PERISCOPE, EYES_SCENE_INNOCENT, EYES_SCENE_COUNT_SHEEP,
        EYES_SCENE_MELT, EYES_SCENE_GHOST, EYES_SCENE_BIG_TAKE, EYES_SCENE_WOLF,
        EYES_SCENE_STARS, EYES_SCENE_AGONY};
    const budget_t *speaking = &k_budgets[FILM_SPEAKING];
    for (unsigned i = 0; i < sizeof(k_gags) / sizeof(k_gags[0]); i++) {
        const tally_t gag = play_scene(k_gags[i]);
        printf("     %-12s %4.1f s, %5.1f outlines/s, %6.0f kB/s, %5.1f bands/s, "
               "%d levels off at most\n",
               eyes_scene_name(k_gags[i]), (double)gag.seconds, (double)a_second(gag.outlines, &gag),
               (double)(a_second(gag.bytes, &gag) / 1000.0f), (double)a_second(gag.transfers, &gag),
               gag.worst_levels);
        CHECK(gag.wrong == 0 && gag.diverged == 0);
        CHECK(gag.worst_levels <= 64);
        CHECK(a_second(gag.outlines, &gag) <= speaking->outlines_max);
        CHECK(a_second(gag.bytes, &gag) / 1000.0f <= speaking->kilobytes_max);
        CHECK(a_second(gag.transfers, &gag) <= speaking->transfers_max);
    }
}

static void waiting_saves_what_it_promised(void)
{
    for (int kind = 0; kind < FILM_COUNT; kind++) {
        const float unheld = (float)s_unheld[kind].outlines;
        const float saved = unheld > 0.0f ? 1.0f - (float)s_played[kind].outlines / unheld : 0.0f;
        CHECK(saved >= k_budgets[kind].saved_min);
    }
}

static void short_of_time_larger_changes_wait_within_their_bound(void)
{
    /* The tight threshold: more is saved, the panel is still a frame the engine drew, and a
     * pixel is off by less than half the way from dark to lit. */
    present_config_t waiting;
    present_config_default(&waiting);
    const film_kind_t kinds[] = {FILM_HEARING, FILM_SPEAKING, FILM_CONVERSATION};
    for (unsigned i = 0; i < sizeof(kinds) / sizeof(kinds[0]); i++) {
        const tally_t tight =
            play(&s_display, kinds[i], k_budgets[kinds[i]].seconds, &waiting, true, NULL);
        printf("     %-12s short of time: %5.1f outlines/s, %2.0f %% of frames held, %d levels "
               "off at most\n",
               film_name(kinds[i]), (double)a_second(tight.outlines, &tight),
               (double)(100.0f * (float)tight.held / (float)tight.frames), tight.worst_levels);
        CHECK(tight.wrong == 0 && tight.diverged == 0);
        CHECK(tight.worst_levels <= 127);
        CHECK(tight.longest_wait_ms < (float)DISPLAY_PRESENT_HOLD_MAX_MS + FRAME_MS);
        CHECK(tight.outlines < s_played[kinds[i]].outlines);
    }
}

static void a_layer_redrawn_over_the_eyes_never_tears_them(void)
{
    /* A layer redrawn at every frame across both eyes (a line of text fading over them): the
     * face's change goes with it at every frame, whatever its size, and the panel is the frame
     * of the moment throughout. */
    present_config_t waiting;
    present_config_default(&waiting);
    const eyes_rect_t across = {.x = 40, .y = 200, .w = 288, .h = 40};
    const tally_t rest = play(&s_display, FILM_REST, 20.0f, &waiting, false, &across);
    CHECK(rest.wrong == 0 && rest.diverged == 0);
    CHECK(rest.held == 0);
    CHECK(rest.worst_levels == 0);
}

static void a_layer_redrawn_beside_the_eyes_costs_no_outline(void)
{
    /* The same layer in a corner the eyes do not reach: the face waits as if it were not there,
     * and works out no more outlines for it. */
    present_config_t waiting;
    present_config_default(&waiting);
    const eyes_rect_t corner = {.x = 0, .y = 0, .w = 40, .h = 24};
    const tally_t rest =
        play(&s_display, FILM_REST, k_budgets[FILM_REST].seconds, &waiting, false, &corner);
    CHECK(rest.wrong == 0 && rest.diverged == 0);
    CHECK(rest.held == s_played[FILM_REST].held);
    CHECK(rest.outlines == s_played[FILM_REST].outlines);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, EYES_EDGE_SOFTNESS_PX);
    play_every_film();
    RUN(the_panel_always_shows_a_frame_the_engine_drew);
    RUN(a_change_that_waits_is_small_and_soon_sent);
    RUN(no_film_costs_more_than_its_budget);
    RUN(no_gag_costs_more_than_a_voice_that_speaks);
    RUN(waiting_saves_what_it_promised);
    RUN(short_of_time_larger_changes_wait_within_their_bound);
    RUN(a_layer_redrawn_over_the_eyes_never_tears_them);
    RUN(a_layer_redrawn_beside_the_eyes_costs_no_outline);
    return test_summary("test_budget");
}
