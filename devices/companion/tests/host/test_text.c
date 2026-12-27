/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* Texts and glyphs: baked from the texts file as it is, complete, read and drawn safely. */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "display_out/text.h"
#include "test.h"
#include "texts/texts.h"

#define W 368
#define H 448

static uint8_t s_cover[W * H];
static uint8_t s_reference[W * H];

/* FNV-1a 64 of a file, its lines read as ending in LF whatever the checkout made of them. */
static uint64_t hash_of_file(const char *path, bool *found)
{
    FILE *file = fopen(path, "rb");
    *found = file != NULL;
    uint64_t value = 0xCBF29CE484222325ull;
    if (file == NULL) {
        return value;
    }
    int byte = fgetc(file);
    while (byte != EOF) {
        const int next = fgetc(file);
        if (!(byte == '\r' && next == '\n')) {
            value ^= (uint64_t)(unsigned char)byte;
            value *= 0x100000001B3ull;
        }
        byte = next;
    }
    fclose(file);
    return value;
}

static void texts_and_glyphs_were_baked_from_the_texts_file_as_it_is(void)
{
    bool found = false;
    const uint64_t now = hash_of_file("/src/resources/texts.json", &found);
    CHECK(found);
    CHECK(texts_baked_from() == now); /* if not: run tools/glyphs/bake.ps1 */
    CHECK(text_font.source_hash == now);
}

static void every_character_of_every_text_has_its_glyph(void)
{
    int missing = 0;
    for (int id = 0; id < TEXT_COUNT; id++) {
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            const char *text = texts_get((text_id_t)id, (texts_language_t)language);
            CHECK(text[0] != '\0');
            for (uint32_t c = text_next(&text); c != 0; c = text_next(&text)) {
                if (text_glyph(&text_font, c) == NULL) {
                    printf("     no glyph for U+%04X (text %d, %s)\n", (unsigned)c, id,
                           texts_code((texts_language_t)language));
                    missing++;
                }
            }
        }
    }
    for (uint32_t c = 0x20; c < 0x7F; c++) {
        missing += text_glyph(&text_font, c) == NULL ? 1 : 0; /* numbers, versions, signs */
    }
    missing += text_glyph(&text_font, text_font.replacement) == NULL ? 1 : 0;
    missing += text_glyph(&text_font, text_font.ellipsis) == NULL ? 1 : 0;
    CHECK(missing == 0);
}

static void the_glyphs_are_sorted_and_inside_their_pool(void)
{
    int unsorted = 0;
    int spilled = 0;
    for (int i = 0; i < text_font.count; i++) {
        const text_glyph_t *g = &text_font.glyphs[i];
        unsorted += i > 0 && text_font.glyphs[i - 1].codepoint >= g->codepoint ? 1 : 0;
        spilled += g->offset + (uint32_t)g->width * g->height > text_font.pool_bytes ? 1 : 0;
    }
    CHECK(unsorted == 0);
    CHECK(spilled == 0);
    CHECK(text_glyph(&text_font, 0x1F600) == NULL); /* one it was never asked for */
}

static void utf8_is_read_one_character_at_a_time(void)
{
    const char *text = "a\xC3\xA9\xE8\x81\x86\xF0\x9F\x98\x80";
    CHECK(text_next(&text) == 'a');
    CHECK(text_next(&text) == 0xE9);
    CHECK(text_next(&text) == 0x8046);
    CHECK(text_next(&text) == 0x1F600);
    CHECK(text_next(&text) == 0);
    CHECK(text_next(&text) == 0); /* it stays at the end */

    /* Malformed: each bad byte reads as U+FFFD, and what follows is still read. */
    const char *cases[] = {
        "\xC3",             /* cut at the end */
        "\xFF" "a",         /* never a UTF-8 byte */
        "\xE8\x81" "a",     /* cut in the middle */
        "\xC0\xAF" "a",     /* the long way round for '/' */
        "\xED\xA0\x80" "a", /* half of a surrogate pair */
        "\x81" "a",         /* a continuation with nothing before it */
        "\xF4\x90\x80\x80" "a", /* beyond U+10FFFF */
    };
    int wrong = 0;
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        const char *p = cases[i];
        const char *end = cases[i] + strlen(cases[i]);
        bool saw_a = false;
        int replaced = 0;
        for (int steps = 0; steps < 16; steps++) {
            const uint32_t c = text_next(&p);
            if (p > end) {
                wrong++; /* read past the terminator */
                break;
            }
            if (c == 0) {
                break;
            }
            saw_a = saw_a || c == 'a';
            replaced += c == 0xFFFD ? 1 : 0;
            wrong += c != 'a' && c != 0xFFFD ? 1 : 0;
        }
        wrong += replaced == 0 || (strchr(cases[i], 'a') != NULL && !saw_a) ? 1 : 0;
    }
    CHECK(wrong == 0);
    const char *none = NULL;
    CHECK(text_next(&none) == 0);
}

static void a_line_is_as_wide_as_its_advances(void)
{
    const text_glyph_t *a = text_glyph(&text_font, 'A');
    const text_glyph_t *b = text_glyph(&text_font, 'B');
    const text_glyph_t *q = text_glyph(&text_font, text_font.replacement);
    CHECK(text_width(&text_font, "") == 0);
    CHECK(text_width(&text_font, "AB") == a->advance + b->advance);
    /* A character with no glyph takes the replacement's room. */
    CHECK(text_width(&text_font, "A\xE2\x98\x83") == a->advance + q->advance);
    CHECK(text_glyph_or_replacement(&text_font, 0x2603) == q);
}

/* Draw a line on a dark screen; return the brightest pixel. */
static int draw_on_dark(const char *text, int x, int baseline, uint8_t alpha)
{
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    text_draw(&text_font, text, x, baseline, alpha, &all, s_cover, W);
    int brightest = 0;
    for (int i = 0; i < W * H; i++) {
        brightest = s_cover[i] > brightest ? s_cover[i] : brightest;
    }
    return brightest;
}

static void a_line_is_drawn_soft_and_never_darker(void)
{
    CHECK(draw_on_dark("Écoute activée", 40, 300, 255) == 255);
    int partial = 0;
    for (int i = 0; i < W * H; i++) {
        partial += s_cover[i] > 0 && s_cover[i] < 255 ? 1 : 0;
    }
    CHECK(partial > 50); /* soft edges */
    /* Half its light: no pixel brighter than half. */
    CHECK(draw_on_dark("Écoute activée", 40, 300, 128) <= 128);
    /* Over a grey, nothing darkens. */
    memset(s_cover, 100, sizeof(s_cover));
    const eyes_rect_t all = {0, 0, W, H};
    text_draw(&text_font, "Écoute activée", 40, 300, 255, &all, s_cover, W);
    int darker = 0;
    int brighter = 0;
    for (int i = 0; i < W * H; i++) {
        darker += s_cover[i] < 100 ? 1 : 0;
        brighter += s_cover[i] > 100 ? 1 : 0;
    }
    CHECK(darker == 0);
    CHECK(brighter > 0);
}

static void the_ink_box_holds_every_lit_pixel(void)
{
    int outside = 0;
    int empty = 0;
    for (int id = 0; id < TEXT_COUNT; id++) {
        for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
            const char *text = texts_get((text_id_t)id, (texts_language_t)language);
            draw_on_dark(text, 30, 380, 255);
            const eyes_rect_t ink = text_ink(&text_font, text, 30, 380);
            empty += ink.w <= 0 || ink.h <= 0 ? 1 : 0;
            for (int y = 0; y < H; y++) {
                for (int x = 0; x < W; x++) {
                    if (s_cover[y * W + x] != 0 &&
                        (x < ink.x || x >= ink.x + ink.w || y < ink.y || y >= ink.y + ink.h)) {
                        outside++;
                    }
                }
            }
        }
    }
    CHECK(outside == 0);
    CHECK(empty == 0);
    CHECK(text_ink(&text_font, "   ", 30, 380).w == 0);
}

static void a_band_draws_its_own_part_only(void)
{
    const char *text = "聆听 Écoute";
    draw_on_dark(text, 24, 200, 255);
    memcpy(s_reference, s_cover, sizeof(s_cover));
    memset(s_cover, 0, sizeof(s_cover));
    const eyes_rect_t top = {0, 0, W, 190};
    const eyes_rect_t bottom = {0, 190, W, H - 190};
    text_draw(&text_font, text, 24, 200, 255, &top, s_cover, W);
    text_draw(&text_font, text, 24, 200, 255, &bottom, s_cover + 190 * W, W);
    CHECK(memcmp(s_cover, s_reference, sizeof(s_cover)) == 0);
    /* A narrow band of its own, across the middle of the line. */
    static uint8_t narrow[20 * H];
    memset(narrow, 0, sizeof(narrow));
    const eyes_rect_t band = {60, 0, 20, H};
    text_draw(&text_font, text, 24, 200, 255, &band, narrow, 20);
    int wrong = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < 20; x++) {
            wrong += narrow[y * 20 + x] != s_reference[y * W + 60 + x] ? 1 : 0;
        }
    }
    CHECK(wrong == 0);
    /* Lines partly off the screen draw what is on it, and nothing beyond: the same lines on a
     * larger canvas, cut to the screen, and one row kept untouched above and below it. */
    enum { OX = 64, OY = 40, WW = W + 2 * OX, HH = H + 2 * OY };
    static uint8_t wide[WW * HH];
    memset(wide, 0, sizeof(wide));
    const eyes_rect_t wide_all = {0, 0, WW, HH};
    text_draw(&text_font, text, -40 + OX, 10 + OY, 255, &wide_all, wide, WW);
    text_draw(&text_font, text, W - 30 + OX, H + 4 + OY, 255, &wide_all, wide, WW);
    static uint8_t guarded[(H + 2) * W];
    memset(guarded, 0xA5, sizeof(guarded));
    uint8_t *screen = guarded + W;
    memset(screen, 0, (size_t)W * H);
    const eyes_rect_t all = {0, 0, W, H};
    text_draw(&text_font, text, -40, 10, 255, &all, screen, W);
    text_draw(&text_font, text, W - 30, H + 4, 255, &all, screen, W);
    int touched = 0;
    for (int x = 0; x < W; x++) {
        touched += guarded[x] != 0xA5 || guarded[(H + 1) * W + x] != 0xA5 ? 1 : 0;
    }
    int differ = 0;
    int lit = 0;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            differ += screen[y * W + x] != wide[(y + OY) * WW + x + OX] ? 1 : 0;
            lit += screen[y * W + x] != 0 ? 1 : 0;
        }
    }
    CHECK(touched == 0);
    CHECK(differ == 0);
    CHECK(lit > 0);
}

static void the_language_is_read_from_its_code(void)
{
    CHECK(texts_language_of("fr") == TEXTS_FR);
    CHECK(texts_language_of("FR") == TEXTS_FR);
    CHECK(texts_language_of("fr-FR") == TEXTS_FR);
    CHECK(texts_language_of("fr_CA") == TEXTS_FR);
    CHECK(texts_language_of("zh-CN") == TEXTS_ZH);
    CHECK(texts_language_of("zh") == TEXTS_ZH);
    CHECK(texts_language_of("de") == TEXTS_DE);
    CHECK(texts_language_of("xx") == TEXTS_EN);
    CHECK(texts_language_of("f") == TEXTS_EN);
    CHECK(texts_language_of("fra") == TEXTS_EN);
    CHECK(texts_language_of("") == TEXTS_EN);
    CHECK(texts_language_of(NULL) == TEXTS_EN);
    CHECK(strcmp(texts_code(TEXTS_IT), "it") == 0);
    CHECK(strcmp(texts_code((texts_language_t)99), "en") == 0);
    CHECK(strcmp(texts_get(TEXT_COUNT, TEXTS_FR), "") == 0);
    CHECK(strcmp(texts_get(TEXT_LISTENING_ON, (texts_language_t)99),
                 texts_get(TEXT_LISTENING_ON, TEXTS_EN)) == 0);
    /* Every language has its own words: no text was copied from another language by mistake
     * where the two languages write it differently. */
    CHECK(strcmp(texts_get(TEXT_LISTENING_ON, TEXTS_FR), texts_get(TEXT_LISTENING_ON, TEXTS_EN)) != 0);
}

static void a_value_takes_its_place_in_a_text(void)
{
    char out[24];
    CHECK(texts_with_text("{} \xE2\x82\xAC", "0,0450", out, sizeof(out)) == 10 &&
          strcmp(out, "0,0450 \xE2\x82\xAC") == 0);
    CHECK(texts_with_text("\xE2\x82\xAC{}", "0.0450", out, sizeof(out)) > 0 &&
          strcmp(out, "\xE2\x82\xAC" "0.0450") == 0);
    CHECK(texts_with_text("Billed: {}", NULL, out, sizeof(out)) > 0 &&
          strcmp(out, "Billed: ") == 0);
    /* Too long for its room: cut, terminated, never inside a character. */
    char small[6];
    CHECK(texts_with_text("{} x", "\xC3\xA9\xC3\xA9\xC3\xA9", small, sizeof(small)) == 4 &&
          strcmp(small, "\xC3\xA9\xC3\xA9") == 0);
}

static void a_number_takes_its_place_in_a_text(void)
{
    char out[24];
    CHECK(texts_with_number("{} %", 60, out, sizeof(out)) == 4 && strcmp(out, "60 %") == 0);
    CHECK(texts_with_number("{}%", 5, out, sizeof(out)) == 2 && strcmp(out, "5%") == 0);
    CHECK(texts_with_number("Volume {}", 100, out, sizeof(out)) > 0 &&
          strcmp(out, "Volume 100") == 0);
    CHECK(texts_with_number("{} {}", -7, out, sizeof(out)) > 0 && strcmp(out, "-7 {}") == 0);
    CHECK(texts_with_number("sans", 3, out, sizeof(out)) == 4 && strcmp(out, "sans") == 0);
    /* Too long for its room: cut, terminated, never inside a character. */
    char small[6];
    CHECK(texts_with_number("{} \xC3\xA9t\xC3\xA9s", 12345, small, sizeof(small)) == 5 &&
          strcmp(small, "12345") == 0);
    CHECK(texts_with_number("\xC3\xA9\xC3\xA9\xC3\xA9", 1, small, sizeof(small)) == 4 &&
          strcmp(small, "\xC3\xA9\xC3\xA9") == 0);
    CHECK(texts_with_number("{}", 0, small, 1) == 0 && small[0] == '\0');
    CHECK(texts_with_number(NULL, 4, out, sizeof(out)) == 0 && out[0] == '\0');
    /* Every language writes the volume with its number. */
    int missing = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        texts_with_number(texts_get(TEXT_VOLUME_VALUE, (texts_language_t)language), 85, out,
                          sizeof(out));
        missing += strstr(out, "85") == NULL || strstr(out, "{}") != NULL ? 1 : 0;
    }
    CHECK(missing == 0);
}

/* A day of a month, each language's way; a date that is none is not written. */
static void a_date_is_written_each_language_s_way(void)
{
    static const struct {
        const char *code;
        const char *christmas_eve;
        const char *first_of_march;
    } cases[] = {
        {"fr", "24 d\xC3\xA9" "c.", "1 mars"},
        {"en", "Dec 24", "Mar 1"},
        {"de", "24. Dez.", "1. M\xC3\xA4rz"},
        {"es", "24 dic", "1 mar"},
        {"it", "24 dic", "1 mar"},
        {"zh", "12\xE6\x9C\x88" "24\xE6\x97\xA5", "3\xE6\x9C\x88" "1\xE6\x97\xA5"},
    };
    char out[32];
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        const texts_language_t language = texts_language_of(cases[i].code);
        CHECK(texts_date(language, 12, 24, out, sizeof(out)) == strlen(cases[i].christmas_eve));
        CHECK(strcmp(out, cases[i].christmas_eve) == 0);
        texts_date(language, 3, 1, out, sizeof(out));
        CHECK(strcmp(out, cases[i].first_of_march) == 0);
    }
    /* Twelve months in every language, each with its day and unlike the month before. */
    int wrong = 0;
    for (int language = 0; language < TEXTS_LANGUAGE_COUNT; language++) {
        char before[32] = "";
        for (int month = 1; month <= 12; month++) {
            const size_t length =
                texts_date((texts_language_t)language, month, 15, out, sizeof(out));
            wrong += length == 0 || strstr(out, "15") == NULL || strstr(out, "{}") != NULL ||
                             strcmp(out, before) == 0
                         ? 1
                         : 0;
            strcpy(before, out);
        }
    }
    CHECK(wrong == 0);
    /* No month, no day: nothing, never a date that is none. */
    const int none[][2] = {{0, 15}, {13, 15}, {-1, 15}, {6, 0}, {6, 32}, {6, -3}};
    for (unsigned i = 0; i < sizeof(none) / sizeof(none[0]); i++) {
        strcpy(out, "kept");
        CHECK(texts_date(TEXTS_FR, none[i][0], none[i][1], out, sizeof(out)) == 0 &&
              out[0] == '\0');
    }
    /* Too long for its room: cut, terminated, never inside a character. */
    char small[6];
    CHECK(texts_date(texts_language_of("fr"), 12, 24, small, sizeof(small)) == 4 &&
          strcmp(small, "24 d") == 0);
    CHECK(texts_date(TEXTS_FR, 12, 24, NULL, 8) == 0);
}

int main(void)
{
    RUN(a_number_takes_its_place_in_a_text);
    RUN(a_value_takes_its_place_in_a_text);
    RUN(a_date_is_written_each_language_s_way);
    RUN(texts_and_glyphs_were_baked_from_the_texts_file_as_it_is);
    RUN(every_character_of_every_text_has_its_glyph);
    RUN(the_glyphs_are_sorted_and_inside_their_pool);
    RUN(utf8_is_read_one_character_at_a_time);
    RUN(a_line_is_as_wide_as_its_advances);
    RUN(a_line_is_drawn_soft_and_never_darker);
    RUN(the_ink_box_holds_every_lit_pixel);
    RUN(a_band_draws_its_own_part_only);
    RUN(the_language_is_read_from_its_code);
    return test_summary("test_text");
}
