/* display_out - the listening clock (see layer_clock.h). */
#include "display_out/layer_clock.h"

#include <math.h>
#include <string.h>

#include "constants.h"

/** The longest count shown: 99 hours, 59 minutes and 59 seconds. */
#define LONGEST_S 359999u
/** The minutes of a day: an hour is told for one of them. */
#define DAY_MINUTES 1440
/** Room left around the figures' cells for the edges of their ink. */
#define INK_MARGIN_PX 2

/** What the clock's line is: one goes before another comes. */
enum {
    SHOWS_NOTHING = 0,
    SHOWS_COUNT, /* how long the listening has lasted */
    SHOWS_HOUR,  /* the hour of the day, its date beside it */
};

void layer_clock_config_default(layer_clock_config_t *cfg)
{
    *cfg = (layer_clock_config_t){
        .dot_radius_px = DISPLAY_DOT_RADIUS_PX,
        .gap_px = DISPLAY_CLOCK_GAP_PX,
        .date_gap_px = DISPLAY_CLOCK_DATE_GAP_PX,
        .light = DISPLAY_CLOCK_LIGHT,
        .fade_ms = DISPLAY_CLOCK_FADE_MS,
    };
}

/* A number below a hundred: one figure or two, or always two. Written by hand: the simulator's
 * engine has no printf (tools/sim/check_wasm.py). */
static char *figures(char *at, unsigned value, bool two)
{
    if (two || value >= 10u) {
        *at++ = (char)('0' + value / 10u);
    }
    *at++ = (char)('0' + value % 10u);
    return at;
}

/* What was written, handed over: cut to the room given, terminated (size is not 0). */
static void give(const char *text, size_t length, char *out, size_t size)
{
    const size_t kept = length < size - 1u ? length : size - 1u;
    memcpy(out, text, kept);
    out[kept] = '\0';
}

void layer_clock_format(uint32_t seconds, char *out, size_t size)
{
    if (size == 0u) {
        return;
    }
    seconds = seconds < LONGEST_S ? seconds : LONGEST_S;
    const unsigned hours = (unsigned)(seconds / 3600u);
    const unsigned minutes = (unsigned)(seconds / 60u % 60u);
    char text[LAYER_CLOCK_TEXT_BYTES];
    char *at = text;
    if (hours > 0u) {
        at = figures(at, hours, false);
        *at++ = ':';
    }
    at = figures(at, minutes, hours > 0u);
    *at++ = ':';
    at = figures(at, (unsigned)(seconds % 60u), true);
    give(text, (size_t)(at - text), out, size);
}

void layer_clock_format_hour(int minute_of_day, char *out, size_t size)
{
    if (size == 0u) {
        return;
    }
    out[0] = '\0';
    if (minute_of_day < 0 || minute_of_day >= DAY_MINUTES) {
        return;
    }
    char text[LAYER_CLOCK_TEXT_BYTES];
    char *at = figures(text, (unsigned)(minute_of_day / 60), true);
    *at++ = ':';
    at = figures(at, (unsigned)(minute_of_day % 60), true);
    give(text, (size_t)(at - text), out, size);
}

static bool is_figure(uint32_t codepoint)
{
    return codepoint >= '0' && codepoint <= '9';
}

/* How wide a character's cell is: a figure, the widest figure's advance; else its own. */
static int cell_of(const layer_clock_t *clock, uint32_t codepoint)
{
    return is_figure(codepoint) ? clock->figure_px
                                : text_glyph_or_replacement(clock->font, codepoint)->advance;
}

/* How wide a line is, each character in its cell. */
static int width_of(const layer_clock_t *clock, const char *utf8)
{
    int width = 0;
    for (uint32_t codepoint = text_next(&utf8); codepoint != 0; codepoint = text_next(&utf8)) {
        width += cell_of(clock, codepoint);
    }
    return width;
}

/* A text kept in its room: cut, when longer, where no character is split. */
static void keep(char *to, size_t room, const char *utf8)
{
    utf8 = utf8 != NULL ? utf8 : "";
    size_t length = strlen(utf8);
    if (length > room - 1u) {
        length = room - 1u;
        /* The cut falls inside a character: back to where that character starts. */
        while (length > 0u && ((unsigned char)utf8[length] & 0xC0) == 0x80) {
            length--;
        }
    }
    memcpy(to, utf8, length);
    to[length] = '\0';
}

void layer_clock_set_note(layer_clock_t *clock, const char *utf8)
{
    keep(clock->note, sizeof(clock->note), utf8);
}

void layer_clock_set_wall(layer_clock_t *clock, const char *hour_utf8, const char *date_utf8)
{
    keep(clock->hour, sizeof(clock->hour), hour_utf8);
    keep(clock->date, sizeof(clock->date), date_utf8); /* shown with an hour, never without */
}

void layer_clock_init(layer_clock_t *clock, const layer_clock_config_t *cfg,
                      const text_font_t *font, int screen_w, int screen_h)
{
    memset(clock, 0, sizeof(*clock));
    clock->cfg = *cfg;
    if (!(clock->cfg.fade_ms >= 1.0f)) {
        clock->cfg.fade_ms = 1.0f;
    }
    clock->font = font;
    clock->screen_w = screen_w;
    clock->screen_h = screen_h;
    for (uint32_t c = '0'; c <= '9'; c++) {
        const int advance = text_glyph_or_replacement(font, c)->advance;
        clock->figure_px = advance > clock->figure_px ? advance : clock->figure_px;
    }
}

void layer_clock_set(layer_clock_t *clock, bool on)
{
    if (on && !clock->on) {
        clock->elapsed_ms = 0u;
        clock->carry_ms = 0.0f;
    }
    clock->on = on;
}

/* The right end of what stands at the dot's left, `widest` wide: the gap before the dot's edge,
 * or further right when the screen's left edge would cut it. */
static int right_end(const layer_clock_t *clock, const layer_dot_look_t *dot, int widest)
{
    const int right = dot->cx - (int)ceilf(clock->cfg.dot_radius_px) - clock->cfg.gap_px;
    const int left = right - widest - INK_MARGIN_PX;
    return right + (left < 0 ? -left : 0);
}

/* Where a line stands across the screen: its text, what goes with it (a count's note under it,
 * an hour's date on its line), and the columns their ink may reach. */
typedef struct {
    int x;      /* the text's first cell */
    int beside; /* the note's first cell, or the date's */
    int left;   /* the ink from here ... */
    int right;  /* ... to here */
} across_t;

/* A count at the dot's left, its note under it: both end at the same right edge. */
static across_t count_across(const layer_clock_t *clock, const layer_dot_look_t *dot, int width,
                             int note_width)
{
    const int widest = width > note_width ? width : note_width;
    const int right = right_end(clock, dot, widest);
    return (across_t){
        .x = right - width, .beside = right - note_width, .left = right - widest, .right = right};
}

/* The hour and its date in the middle of the top, moving across as the dot does: side by side,
 * the hour first; on either side of the dot when it stands in their way (a dot at the top's
 * middle), the hour ending where a count does. */
static across_t hour_across(const layer_clock_t *clock, const layer_dot_look_t *dot, int width,
                            int date_width)
{
    const int reach = (int)ceilf(clock->cfg.dot_radius_px) + clock->cfg.gap_px;
    const int gap = date_width > 0 ? clock->cfg.date_gap_px : 0;
    const int pair = width + gap + date_width;
    const int x = clock->screen_w / 2 + dot->dx - pair / 2;
    const bool in_their_way = x < dot->cx + reach && x + pair > dot->cx - reach;
    if (!in_their_way) {
        return (across_t){.x = x, .beside = x + width + gap, .left = x, .right = x + pair};
    }
    const int right = right_end(clock, dot, width);
    const int date_x = dot->cx + reach;
    return (across_t){.x = right - width,
                      .beside = date_x,
                      .left = right - width,
                      .right = date_width > 0 ? date_x + date_width : right};
}

/* Where the next look stands: a count at the dot's left, its figures' middle on the dot's, its
 * note under it; the hour and its date on that line too, in the middle of the top. */
static void compose(layer_clock_t *clock, const layer_dot_look_t *dot)
{
    layer_clock_look_t *next = &clock->next;
    next->shown = clock->fade > 0.0f;
    next->alpha = (uint8_t)lroundf((float)clock->cfg.light * clock->fade);
    /* The note is a count's (the person's meter), the date an hour's. */
    const bool hour = clock->showing == SHOWS_HOUR;
    if (hour) {
        memcpy(next->text, clock->hour, sizeof(next->text));
        memcpy(next->date, clock->date, sizeof(next->date));
        next->note[0] = '\0';
    } else {
        layer_clock_format(clock->elapsed_ms / 1000u, next->text, sizeof(next->text));
        memcpy(next->note, clock->note, sizeof(next->note));
        next->date[0] = '\0';
    }
    const bool noted = next->note[0] != '\0';
    const int width = width_of(clock, next->text);
    next->width = (int16_t)width;
    next->note_width = (int16_t)(noted ? width_of(clock, next->note) : 0);
    next->date_width = (int16_t)width_of(clock, next->date);
    const across_t across = hour ? hour_across(clock, dot, width, next->date_width)
                                 : count_across(clock, dot, width, next->note_width);
    const text_glyph_t *zero = text_glyph_or_replacement(clock->font, (uint32_t)'0');
    int baseline = dot->cy + zero->top - zero->height / 2;
    const int line = clock->font->ascent + clock->font->descent;
    /* Inside the screen whatever the dot's place: pushed in, both lines together, from an edge
     * they would leave. */
    const int top = baseline - clock->font->ascent - INK_MARGIN_PX;
    baseline += top < 0 ? -top : 0;
    const int bottom = baseline + (noted ? line : 0) + clock->font->descent + INK_MARGIN_PX;
    baseline -= bottom > clock->screen_h ? bottom - clock->screen_h : 0;
    const int last_baseline = baseline + (noted ? line : 0);
    int x0 = (across.left - INK_MARGIN_PX) & ~1;
    int y0 = (baseline - clock->font->ascent - INK_MARGIN_PX) & ~1;
    int x1 = (across.right + INK_MARGIN_PX + 1) & ~1;
    int y1 = (last_baseline + clock->font->descent + INK_MARGIN_PX + 1) & ~1;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > clock->screen_w ? clock->screen_w & ~1 : x1;
    y1 = y1 > clock->screen_h ? clock->screen_h & ~1 : y1;
    next->x = (int16_t)across.x;
    next->baseline = (int16_t)baseline;
    next->note_x = (int16_t)(hour ? across.x : across.beside);
    next->note_baseline = (int16_t)last_baseline;
    next->date_x = (int16_t)(hour ? across.beside : across.x);
    next->box = (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0), (int16_t)(y1 - y0)};
}

/* What the line should be now: a count while the companion listens, else the hour if one is
 * known. */
static uint8_t wanted_of(const layer_clock_t *clock)
{
    if (clock->on) {
        return SHOWS_COUNT;
    }
    return clock->hour[0] != '\0' ? SHOWS_HOUR : SHOWS_NOTHING;
}

void layer_clock_update(layer_clock_t *clock, float dt_ms, const layer_dot_look_t *dot)
{
    if (dt_ms > 0.0f) {
        if (clock->on) {
            /* Whole milliseconds counted, the rest carried; never past the longest count, so
             * that no conversion overflows, whatever the frame's length. */
            const uint32_t longest_ms = LONGEST_S * 1000u;
            clock->carry_ms = fminf(clock->carry_ms + dt_ms, (float)longest_ms);
            const uint32_t whole = (uint32_t)clock->carry_ms;
            clock->carry_ms -= (float)whole;
            const uint32_t room = longest_ms - clock->elapsed_ms;
            clock->elapsed_ms += whole < room ? whole : room;
        }
        const float step = dt_ms / clock->cfg.fade_ms;
        const uint8_t wanted = wanted_of(clock);
        if (clock->showing != wanted && clock->fade > 0.0f) {
            /* What is there goes first: the line changes at no light, never under the eye. */
            clock->fade = fmaxf(clock->fade - step, 0.0f);
        } else {
            clock->showing = wanted;
            clock->fade = wanted != SHOWS_NOTHING ? fminf(clock->fade + step, 1.0f) : 0.0f;
        }
    }
    compose(clock, dot);
}

const layer_clock_look_t *layer_clock_look(const layer_clock_t *clock)
{
    return &clock->next;
}

static bool same_box(const eyes_rect_t *a, const eyes_rect_t *b)
{
    return a->x == b->x && a->y == b->y && a->w == b->w && a->h == b->h;
}

int layer_clock_dirty(const layer_clock_t *clock, eyes_rect_t out[2])
{
    const layer_clock_look_t *was = &clock->presented;
    const layer_clock_look_t *is = &clock->next;
    if (!was->shown && !is->shown) {
        return 0;
    }
    const bool same_place = same_box(&was->box, &is->box) && was->x == is->x &&
                            was->baseline == is->baseline && was->note_x == is->note_x &&
                            was->note_baseline == is->note_baseline;
    if (was->shown == is->shown && same_place && was->alpha == is->alpha &&
        strcmp(was->text, is->text) == 0 && strcmp(was->note, is->note) == 0 &&
        strcmp(was->date, is->date) == 0) {
        return 0;
    }
    int count = 0;
    if (was->shown) {
        out[count++] = was->box;
    }
    if (is->shown && !(was->shown && same_place)) {
        out[count++] = is->box;
    }
    return count;
}

void layer_clock_presented(layer_clock_t *clock)
{
    clock->presented = clock->next;
}

/* A line drawn character by character, each in its cell: a figure in the middle of its own, so
 * that a 1 and an 8 take the same room. */
static void draw_cells(const layer_clock_t *clock, const char *utf8, int x, int baseline,
                       uint8_t alpha, const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    int cell_x = x;
    const char *next = utf8;
    for (;;) {
        const char *at = next;
        const uint32_t codepoint = text_next(&next);
        if (codepoint == 0) {
            return;
        }
        const int cell = cell_of(clock, codepoint);
        const int advance = text_glyph_or_replacement(clock->font, codepoint)->advance;
        char one[5] = {0};
        const size_t bytes = (size_t)(next - at) < sizeof(one) ? (size_t)(next - at) : 4u;
        memcpy(one, at, bytes);
        text_draw(clock->font, one, cell_x + (cell - advance) / 2, baseline, alpha, band,
                  coverage, stride);
        cell_x += cell;
    }
}

/* One of the clock's lines, drawn where a band reaches it: a band that reaches none of its ink
 * (its cells and the margin around them) is left as it is, without a character looked up. The
 * face's bands are sent at every frame and none reaches the clock: read line by line, they cost
 * a frame half a millisecond with the hour and its date shown (the 1.75C, 2026-12-23). */
static void draw_line(const layer_clock_t *clock, const char *utf8, int x, int width,
                      int baseline, uint8_t alpha, const eyes_rect_t *band, uint8_t *coverage,
                      int stride)
{
    const int top = baseline - clock->font->ascent - INK_MARGIN_PX;
    const int bottom = baseline + clock->font->descent + INK_MARGIN_PX;
    const bool reached = width > 0 && x - INK_MARGIN_PX < band->x + band->w &&
                         x + width + INK_MARGIN_PX > band->x && top < band->y + band->h &&
                         bottom > band->y;
    if (reached) {
        draw_cells(clock, utf8, x, baseline, alpha, band, coverage, stride);
    }
}

void layer_clock_draw(const layer_clock_t *clock, const eyes_rect_t *band, uint8_t *coverage,
                      int stride)
{
    const layer_clock_look_t *look = &clock->next;
    if (!look->shown || look->alpha == 0) {
        return;
    }
    draw_line(clock, look->text, look->x, look->width, look->baseline, look->alpha, band,
              coverage, stride);
    draw_line(clock, look->note, look->note_x, look->note_width, look->note_baseline,
              look->alpha, band, coverage, stride);
    draw_line(clock, look->date, look->date_x, look->date_width, look->baseline, look->alpha,
              band, coverage, stride);
}
