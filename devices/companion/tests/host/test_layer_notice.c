/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* A notice: one line under the eyes that fades in, stays, fades out, and asks for no more
 * redrawing than it needs. */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/layer_notice.h"
#include "test.h"
#include "texts/texts.h"

#define W 368
#define H 448
#define FRAME_MS (1000.0f / 60.0f)
#define TOTAL_MS (DISPLAY_NOTICE_FADE_IN_MS + DISPLAY_NOTICE_HOLD_MS + DISPLAY_NOTICE_FADE_OUT_MS)

static layer_notice_t s_notice;
static uint8_t s_cover[W * H];

static void start(void)
{
    layer_notice_config_t cfg;
    layer_notice_config_default(&cfg);
    layer_notice_init(&s_notice, &cfg, &text_font, W, H);
}

static void draw_all(void)
{
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    layer_notice_draw(&s_notice, &all, s_cover, W);
}

static int lit_pixels(void)
{
    int lit = 0;
    for (int i = 0; i < W * H; i++) {
        lit += s_cover[i] != 0 ? 1 : 0;
    }
    return lit;
}

static bool even_and_inside(const eyes_rect_t *r)
{
    return r->x % 2 == 0 && r->y % 2 == 0 && r->w % 2 == 0 && r->h % 2 == 0 && r->w > 0 &&
           r->h > 0 && r->x >= 0 && r->y >= 0 && r->x + r->w <= W && r->y + r->h <= H;
}

static bool lit_inside(const eyes_rect_t *r)
{
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            if (s_cover[y * W + x] != 0 &&
                (x < r->x || x >= r->x + r->w || y < r->y || y >= r->y + r->h)) {
                return false;
            }
        }
    }
    return true;
}

/* Is the pixel whole on a screen whose corners are rounded to `radius`? */
static bool whole_on_screen(int x, int y, float radius)
{
    if (x < 0 || y < 0 || x >= W || y >= H) {
        return false;
    }
    const float cx = x + 0.5f < radius            ? radius
                     : x + 0.5f > (float)W - radius ? (float)W - radius
                                                    : -1.0f;
    const float cy = y + 0.5f < radius            ? radius
                     : y + 0.5f > (float)H - radius ? (float)H - radius
                                                    : -1.0f;
    if (cx < 0.0f || cy < 0.0f) {
        return true;
    }
    const float far_x = fmaxf(fabsf((float)x - cx), fabsf((float)(x + 1) - cx));
    const float far_y = fmaxf(fabsf((float)y - cy), fabsf((float)(y + 1) - cy));
    return far_x * far_x + far_y * far_y <= radius * radius;
}

static void nothing_is_shown_until_a_line_is_given(void)
{
    start();
    CHECK(!layer_notice_active(&s_notice));
    CHECK(strcmp(layer_notice_text(&s_notice), "") == 0);
    eyes_rect_t rects[2];
    CHECK(layer_notice_dirty(&s_notice, rects) == 0);
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void a_line_fades_in_stays_and_fades_out(void)
{
    start();
    layer_notice_show(&s_notice, "Écoute activée");
    int previous = layer_notice_alpha(&s_notice);
    int largest_step = 0;
    int first_full = -1;
    int last_full = -1;
    int frames = 0;
    bool down = false;
    int rose_after_falling = 0;
    while (layer_notice_active(&s_notice) && frames < 1000) {
        layer_notice_update(&s_notice, FRAME_MS);
        frames++;
        const int alpha = layer_notice_alpha(&s_notice);
        largest_step = abs(alpha - previous) > largest_step ? abs(alpha - previous) : largest_step;
        if (alpha == 255) {
            first_full = first_full < 0 ? frames : first_full;
            last_full = frames;
        }
        rose_after_falling += down && alpha > previous ? 1 : 0;
        down = down || alpha < previous;
        previous = alpha;
    }
    const float in_ms = (float)first_full * FRAME_MS;
    const float held_ms = (float)(last_full - first_full) * FRAME_MS;
    const float total_ms = (float)frames * FRAME_MS;
    printf("     full after %.0f ms, held %.0f ms, gone after %.0f ms, largest step %d\n",
           (double)in_ms, (double)held_ms, (double)total_ms, largest_step);
    CHECK_NEAR(in_ms, DISPLAY_NOTICE_FADE_IN_MS, FRAME_MS + 1.0f);
    CHECK_NEAR(held_ms, DISPLAY_NOTICE_HOLD_MS, 2.0f * FRAME_MS);
    CHECK_NEAR(total_ms, TOTAL_MS, 2.0f * FRAME_MS);
    CHECK(largest_step <= 40); /* a fade, not a jump */
    CHECK(rose_after_falling == 0);
    CHECK(!layer_notice_active(&s_notice));
    CHECK(layer_notice_alpha(&s_notice) == 0);
}

static void every_line_sits_centred_under_the_eyes_whole_on_the_screen(void)
{
    int outside = 0;
    int off_centre = 0;
    int on_the_eyes = 0;
    int blank = 0;
    for (int id = 0; id < TEXT_COUNT; id++) {
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            start();
            const char *text = texts_get((text_id_t)id, (texts_language_t)language);
            layer_notice_show(&s_notice, text);
            layer_notice_update(&s_notice, DISPLAY_NOTICE_FADE_IN_MS + 100.0f);
            CHECK(strcmp(layer_notice_text(&s_notice), text) == 0); /* not cut */
            draw_all();
            int left = W;
            int right = -1;
            int top = H;
            for (int y = 0; y < H; y++) {
                for (int x = 0; x < W; x++) {
                    if (s_cover[y * W + x] != 0) {
                        outside += whole_on_screen(x, y, DISPLAY_SAFE_CORNER_RADIUS_PX) ? 0 : 1;
                        left = x < left ? x : left;
                        right = x > right ? x : right;
                        top = y < top ? y : top;
                    }
                }
            }
            blank += right < 0 ? 1 : 0;
            off_centre += abs(left - (W - 1 - right)) > 3 ? 1 : 0;
            /* Below the eyes, even widened by an expression. */
            const float eyes_y = 0.5f * (float)H - EYES_CENTER_ABOVE_MIDDLE_PX;
            on_the_eyes += top <= (int)(eyes_y + 1.3f * EYES_HALF_HEIGHT_PX) ? 1 : 0;
        }
    }
    CHECK(outside == 0);
    CHECK(off_centre == 0);
    CHECK(on_the_eyes == 0);
    CHECK(blank == 0);
}

static void a_line_too_long_is_cut_and_ends_with_an_ellipsis(void)
{
    start();
    /* Too wide, though short in bytes: cut by its width. */
    char wide[61];
    memset(wide, 'W', sizeof(wide) - 1);
    wide[sizeof(wide) - 1] = '\0';
    layer_notice_show(&s_notice, wide);
    CHECK(text_width(&text_font, layer_notice_text(&s_notice)) <= W - 2 * DISPLAY_NOTICE_MARGIN_PX);
    CHECK(strstr(layer_notice_text(&s_notice), "\xE2\x80\xA6") != NULL);
    /* Too long in bytes as well. */
    char long_text[300];
    memset(long_text, 'W', sizeof(long_text) - 1);
    long_text[sizeof(long_text) - 1] = '\0';
    layer_notice_show(&s_notice, long_text);
    const char *shown = layer_notice_text(&s_notice);
    const size_t length = strlen(shown);
    CHECK(length >= 3 && strcmp(shown + length - 3, "\xE2\x80\xA6") == 0);
    CHECK(text_width(&text_font, shown) <= W - 2 * DISPLAY_NOTICE_MARGIN_PX);
    CHECK(length < LAYER_NOTICE_MAX_BYTES);
    /* Cut between two characters, never inside one, also when the bytes run out first. */
    char accents[2 * 140 + 1];
    for (int i = 0; i < 140; i++) {
        accents[2 * i] = (char)0xC3;
        accents[2 * i + 1] = (char)0xA9; /* é */
    }
    accents[sizeof(accents) - 1] = '\0';
    layer_notice_show(&s_notice, accents);
    shown = layer_notice_text(&s_notice);
    int broken = 0;
    for (uint32_t c = text_next(&shown); c != 0; c = text_next(&shown)) {
        broken += c != 0xE9 && c != 0x2026 ? 1 : 0;
    }
    CHECK(broken == 0);
    CHECK(text_width(&text_font, layer_notice_text(&s_notice)) <= W - 2 * DISPLAY_NOTICE_MARGIN_PX);
}

static void it_asks_for_a_redraw_only_while_it_changes(void)
{
    start();
    eyes_rect_t rects[2];
    layer_notice_show(&s_notice, "Écoute activée");
    int bad = 0;
    int redraws = 0;
    int frames = 0;
    int during_hold = 0;
    while (frames < 1000) {
        layer_notice_update(&s_notice, FRAME_MS);
        frames++;
        const int count = layer_notice_dirty(&s_notice, rects);
        draw_all();
        for (int i = 0; i < count; i++) {
            bad += even_and_inside(&rects[i]) ? 0 : 1;
        }
        if (lit_pixels() > 0) {
            bool covered = false;
            for (int i = 0; i < count; i++) {
                covered = covered || lit_inside(&rects[i]);
            }
            bad += count > 0 && !covered ? 1 : 0;
        }
        const float age = (float)frames * FRAME_MS;
        during_hold += age > DISPLAY_NOTICE_FADE_IN_MS + 2.0f * FRAME_MS &&
                               age < DISPLAY_NOTICE_FADE_IN_MS + DISPLAY_NOTICE_HOLD_MS - FRAME_MS
                           ? count
                           : 0;
        redraws += count > 0 ? 1 : 0;
        layer_notice_presented(&s_notice);
        if (!layer_notice_active(&s_notice) && layer_notice_dirty(&s_notice, rects) == 0) {
            break;
        }
    }
    printf("     %d frames redrawn out of %d\n", redraws, frames);
    CHECK(bad == 0);
    CHECK(during_hold == 0); /* a line that stays still is not sent again */
    CHECK(redraws > 10);     /* its fades are */
    CHECK(layer_notice_dirty(&s_notice, rects) == 0);
    draw_all();
    CHECK(lit_pixels() == 0);
}

static void another_line_replaces_it_at_once(void)
{
    start();
    eyes_rect_t rects[2];
    layer_notice_show(&s_notice, "Écoute activée");
    layer_notice_update(&s_notice, 1000.0f);
    layer_notice_presented(&s_notice);
    draw_all();
    static uint8_t first[W * H];
    memcpy(first, s_cover, sizeof(first));
    layer_notice_show(&s_notice, "Redémarrage…");
    const int count = layer_notice_dirty(&s_notice, rects);
    /* Where the first one was is redrawn, to clear it. */
    bool cleared = false;
    memcpy(s_cover, first, sizeof(first));
    for (int i = 0; i < count; i++) {
        cleared = cleared || lit_inside(&rects[i]);
    }
    CHECK(count >= 1 && cleared);
    CHECK(strcmp(layer_notice_text(&s_notice), "Redémarrage…") == 0);
    CHECK(layer_notice_alpha(&s_notice) < 64); /* the new one fades in */
    /* And where the new one is drawn is redrawn too. */
    layer_notice_update(&s_notice, 1000.0f);
    draw_all();
    bool drawn = false;
    for (int i = 0; i < count; i++) {
        drawn = drawn || lit_inside(&rects[i]);
    }
    CHECK(drawn);
}

static void the_same_line_again_stays_longer_without_a_jump(void)
{
    start();
    layer_notice_show(&s_notice, "Écoute activée");
    /* Half way through its fade out. */
    layer_notice_update(&s_notice, DISPLAY_NOTICE_FADE_IN_MS + DISPLAY_NOTICE_HOLD_MS +
                                       0.5f * DISPLAY_NOTICE_FADE_OUT_MS);
    const int before = layer_notice_alpha(&s_notice);
    CHECK(before > 30 && before < 225);
    layer_notice_show(&s_notice, "Écoute activée");
    CHECK(abs(layer_notice_alpha(&s_notice) - before) <= 8); /* no jump */
    int full_frames = 0;
    for (int i = 0; i < 300 && layer_notice_active(&s_notice); i++) {
        layer_notice_update(&s_notice, FRAME_MS);
        full_frames += layer_notice_alpha(&s_notice) == 255 ? 1 : 0;
    }
    CHECK_NEAR((float)full_frames * FRAME_MS, DISPLAY_NOTICE_HOLD_MS, 3.0f * FRAME_MS);
}

static void a_long_life_of_notices_leaves_none_behind(void)
{
    start();
    uint32_t draw = 99u;
    long stuck = 0;
    long bad_alpha = 0;
    float since_show = 0.0f;
    for (long step = 0; step < 200000; step++) {
        draw = draw * 1664525u + 1013904223u;
        if ((draw >> 24) < 2) {
            const int id = (int)((draw >> 8) % TEXT_COUNT);
            const int language = (int)((draw >> 4) % TEXTS_LANGUAGE_COUNT);
            layer_notice_show(&s_notice, texts_get((text_id_t)id, (texts_language_t)language));
            since_show = 0.0f;
        }
        const float dt = FRAME_MS * (float)(1 + ((draw >> 16) % 4u));
        layer_notice_update(&s_notice, dt);
        since_show += dt;
        layer_notice_presented(&s_notice);
        stuck += layer_notice_active(&s_notice) && since_show > TOTAL_MS + 100.0f ? 1 : 0;
        bad_alpha += !layer_notice_active(&s_notice) && layer_notice_alpha(&s_notice) != 0 ? 1 : 0;
    }
    CHECK(stuck == 0);
    CHECK(bad_alpha == 0);
}

/* Every line the listening says fits whole, in every language: none ends cut by an ellipsis. */
static void every_notice_fits_whole_in_every_language(void)
{
    const text_id_t notices[] = {
        TEXT_LISTENING_ON,         TEXT_LISTENING_OFF,      TEXT_NOTICE_CAP_REACHED,
        TEXT_NOTICE_CONNECTION_LOST, TEXT_NOTICE_TAKEN_ELSEWHERE, TEXT_NOTICE_UNREACHABLE,
        TEXT_NOTICE_KEY_REFUSED,   TEXT_NOTICE_NOT_CONNECTED, TEXT_NOTICE_BUSY,
        TEXT_NOTICE_TOO_SOON,      TEXT_NOTICE_AGENT_UNSET, TEXT_NOTICE_BUDGET_REACHED,
        TEXT_NOTICE_REFUSED,       TEXT_NOTICE_VOICE_UNAVAILABLE, TEXT_NOTICE_SAFE_MODE,
        TEXT_NOTICE_WAITING,       TEXT_NOTICE_INITIALISING, TEXT_NOTICE_MODEL_UNSUPPORTED,
        TEXT_NOTICE_FINISHING,     TEXT_NOTICE_ON_THE_PHONE,
    };
    const int limit = W - 2 * DISPLAY_NOTICE_MARGIN_PX;
    for (size_t i = 0; i < sizeof(notices) / sizeof(notices[0]); i++) {
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            const char *line = texts_get(notices[i], (texts_language_t)language);
            char fitted[LAYER_NOTICE_MAX_BYTES];
            text_fit(&text_font, line, limit, fitted, sizeof(fitted));
            const bool whole = strcmp(fitted, line) == 0;
            CHECK(whole && line[0] != '\0');
            if (!whole) {
                printf("  cut: notice %d in language %d (%d px for %d)\n", (int)notices[i],
                       language, text_width(&text_font, line), limit);
            }
        }
    }
}

/* The vendor's bill said at the end (design 2026-12-17), with an amount and a count as long as a
 * session's would be, fits whole too: its cost, else its credits. */
static void the_vendors_bill_fits_whole_in_every_language(void)
{
    const int limit = W - 2 * DISPLAY_NOTICE_MARGIN_PX;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        const texts_language_t lang = (texts_language_t)language;
        char amount[32];
        char credits[48];
        char lines[2][LAYER_NOTICE_MAX_BYTES];
        texts_with_text(texts_get(TEXT_MONEY_USD, lang), "12,34", amount, sizeof(amount));
        texts_with_number(texts_get(TEXT_CREDITS, lang), 99999, credits, sizeof(credits));
        texts_with_text(texts_get(TEXT_NOTICE_VENDOR_BILL, lang), amount, lines[0],
                        sizeof(lines[0]));
        texts_with_text(texts_get(TEXT_NOTICE_VENDOR_BILL, lang), credits, lines[1],
                        sizeof(lines[1]));
        for (int i = 0; i < 2; i++) {
            char fitted[LAYER_NOTICE_MAX_BYTES];
            text_fit(&text_font, lines[i], limit, fitted, sizeof(fitted));
            CHECK(strcmp(fitted, lines[i]) == 0);
            if (strcmp(fitted, lines[i]) != 0) {
                printf("  cut: the bill in language %d (%d px for %d)\n", language,
                       text_width(&text_font, lines[i]), limit);
            }
        }
    }
}

int main(void)
{
    RUN(every_notice_fits_whole_in_every_language);
    RUN(the_vendors_bill_fits_whole_in_every_language);
    RUN(nothing_is_shown_until_a_line_is_given);
    RUN(a_line_fades_in_stays_and_fades_out);
    RUN(every_line_sits_centred_under_the_eyes_whole_on_the_screen);
    RUN(a_line_too_long_is_cut_and_ends_with_an_ellipsis);
    RUN(it_asks_for_a_redraw_only_while_it_changes);
    RUN(another_line_replaces_it_at_once);
    RUN(the_same_line_again_stays_longer_without_a_jump);
    RUN(a_long_life_of_notices_leaves_none_behind);
    return test_summary("test_layer_notice");
}
