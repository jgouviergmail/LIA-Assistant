/* display_out - the listening clock (see layer_clock.h). */
#include "display_out/layer_clock.h"

#include <math.h>
#include <string.h>

#include "constants.h"

/** The longest count shown: 99 hours, 59 minutes and 59 seconds. */
#define LONGEST_S 359999u
/** Room left around the figures' cells for the edges of their ink. */
#define INK_MARGIN_PX 2

void layer_clock_config_default(layer_clock_config_t *cfg)
{
    *cfg = (layer_clock_config_t){
        .dot_radius_px = DISPLAY_DOT_RADIUS_PX,
        .gap_px = DISPLAY_CLOCK_GAP_PX,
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
    const size_t length = (size_t)(at - text);
    const size_t kept = length < size - 1u ? length : size - 1u;
    memcpy(out, text, kept);
    out[kept] = '\0';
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

void layer_clock_set_note(layer_clock_t *clock, const char *utf8)
{
    utf8 = utf8 != NULL ? utf8 : "";
    size_t length = strlen(utf8);
    if (length > sizeof(clock->note) - 1u) {
        length = sizeof(clock->note) - 1u;
        /* The cut falls inside a character: back to where that character starts. */
        while (length > 0u && ((unsigned char)utf8[length] & 0xC0) == 0x80) {
            length--;
        }
    }
    memcpy(clock->note, utf8, length);
    clock->note[length] = '\0';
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

/* Where the text stands, at the dot's left, its figures' middle on the dot's, and its note under
 * it, both ending at the same right edge: the next look. */
static void compose(layer_clock_t *clock, const layer_dot_look_t *dot)
{
    layer_clock_look_t *next = &clock->next;
    next->shown = clock->fade > 0.0f;
    next->alpha = (uint8_t)lroundf((float)clock->cfg.light * clock->fade);
    layer_clock_format(clock->elapsed_ms / 1000u, next->text, sizeof(next->text));
    memcpy(next->note, clock->note, sizeof(next->note));
    const bool noted = next->note[0] != '\0';
    const int width = width_of(clock, next->text);
    const int note_width = noted ? width_of(clock, next->note) : 0;
    const int widest = width > note_width ? width : note_width;
    const text_glyph_t *zero = text_glyph_or_replacement(clock->font, (uint32_t)'0');
    int right = dot->cx - (int)ceilf(clock->cfg.dot_radius_px) - clock->cfg.gap_px;
    int baseline = dot->cy + zero->top - zero->height / 2;
    const int line = clock->font->ascent + clock->font->descent;
    /* Inside the screen whatever the dot's place: pushed in, both lines together, from an edge
     * they would leave. */
    const int top = baseline - clock->font->ascent - INK_MARGIN_PX;
    baseline += top < 0 ? -top : 0;
    const int bottom = baseline + (noted ? line : 0) + clock->font->descent + INK_MARGIN_PX;
    baseline -= bottom > clock->screen_h ? bottom - clock->screen_h : 0;
    const int left = right - widest - INK_MARGIN_PX;
    right += left < 0 ? -left : 0;
    const int last_baseline = baseline + (noted ? line : 0);
    int x0 = (right - widest - INK_MARGIN_PX) & ~1;
    int y0 = (baseline - clock->font->ascent - INK_MARGIN_PX) & ~1;
    int x1 = (right + INK_MARGIN_PX + 1) & ~1;
    int y1 = (last_baseline + clock->font->descent + INK_MARGIN_PX + 1) & ~1;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > clock->screen_w ? clock->screen_w & ~1 : x1;
    y1 = y1 > clock->screen_h ? clock->screen_h & ~1 : y1;
    next->x = (int16_t)(right - width);
    next->baseline = (int16_t)baseline;
    next->note_x = (int16_t)(right - note_width);
    next->note_baseline = (int16_t)last_baseline;
    next->box = (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0), (int16_t)(y1 - y0)};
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
        clock->fade = clock->on ? fminf(clock->fade + step, 1.0f) : fmaxf(clock->fade - step, 0.0f);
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
        strcmp(was->text, is->text) == 0 && strcmp(was->note, is->note) == 0) {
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

void layer_clock_draw(const layer_clock_t *clock, const eyes_rect_t *band, uint8_t *coverage,
                      int stride)
{
    const layer_clock_look_t *look = &clock->next;
    if (!look->shown || look->alpha == 0) {
        return;
    }
    draw_cells(clock, look->text, look->x, look->baseline, look->alpha, band, coverage, stride);
    if (look->note[0] != '\0') {
        draw_cells(clock, look->note, look->note_x, look->note_baseline, look->alpha, band,
                   coverage, stride);
    }
}
