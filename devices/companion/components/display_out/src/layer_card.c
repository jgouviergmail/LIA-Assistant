/* display_out - the status card (see layer_card.h). */
#include "display_out/layer_card.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "texts/texts.h"

/** Between a bar's line of text and its knob's top. */
#define LINE_TO_KNOB_PX 4
/** The whole of a bar's scale: its bounds keep within it. */
#define BAR_FULL 100
/** The pages: its rows, then its bars. */
#define PAGE_COUNT 2

void layer_card_config_default(layer_card_config_t *cfg)
{
    *cfg = (layer_card_config_t){
        .hold_ms = (float)DISPLAY_CARD_HOLD_MS,
        .dark_wait_ms = (float)DISPLAY_CARD_DARK_WAIT_MS,
        .row_px = DISPLAY_CARD_ROW_PX,
        .gap_px = DISPLAY_CARD_GAP_PX,
        .margin_px = DISPLAY_CARD_MARGIN_PX,
        .label_light = DISPLAY_CARD_LABEL_LIGHT,
        .bar_step = DISPLAY_CARD_BAR_STEP,
        .bar_margin_px = DISPLAY_CARD_BAR_MARGIN_PX,
        .bar_gap_px = DISPLAY_CARD_BAR_GAP_PX,
        .track_px = DISPLAY_CARD_TRACK_PX,
        .knob_px = DISPLAY_CARD_KNOB_PX,
        .track_light = DISPLAY_CARD_TRACK_LIGHT,
        .page_dot_px = DISPLAY_CARD_PAGE_DOT_PX,
        .page_dot_gap_px = DISPLAY_CARD_PAGE_DOT_GAP_PX,
        .page_dot_bottom_px = DISPLAY_CARD_PAGE_DOT_BOTTOM_PX,
    };
}

void layer_card_config_round(layer_card_config_t *cfg)
{
    cfg->round = true;
}

void layer_card_init(layer_card_t *card, const layer_card_config_t *cfg, const text_font_t *font,
                     int screen_w, int screen_h)
{
    memset(card, 0, sizeof(*card));
    card->cfg = *cfg;
    card->cfg.hold_ms = fmaxf(card->cfg.hold_ms, 0.0f);
    card->cfg.dark_wait_ms = fmaxf(card->cfg.dark_wait_ms, 1.0f);
    card->cfg.row_px = card->cfg.row_px < 1 ? 1 : card->cfg.row_px;
    card->cfg.bar_step = card->cfg.bar_step < 1 ? 1 : card->cfg.bar_step;
    card->font = font;
    card->screen_w = screen_w;
    card->screen_h = screen_h;
    card->phase = LAYER_CARD_OFF;
    card->page = LAYER_CARD_ROWS;
    card->touch_bar = -1;
}

static int within(int value, int low, int high)
{
    return value < low ? low : value > high ? high : value;
}

static eyes_rect_t join(eyes_rect_t a, eyes_rect_t b)
{
    if (a.w <= 0 || a.h <= 0) {
        return b;
    }
    if (b.w <= 0 || b.h <= 0) {
        return a;
    }
    const int x0 = a.x < b.x ? a.x : b.x;
    const int y0 = a.y < b.y ? a.y : b.y;
    const int x1 = a.x + a.w > b.x + b.w ? a.x + a.w : b.x + b.w;
    const int y1 = a.y + a.h > b.y + b.h ? a.y + a.h : b.y + b.h;
    return (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 - x0), (int16_t)(y1 - y0)};
}

/* On even coordinates, inside the screen. */
static eyes_rect_t even_inside(const layer_card_t *card, eyes_rect_t r)
{
    int x0 = r.x & ~1;
    int y0 = r.y & ~1;
    int x1 = (r.x + r.w + 1) & ~1;
    int y1 = (r.y + r.h + 1) & ~1;
    x0 = x0 < 0 ? 0 : x0;
    y0 = y0 < 0 ? 0 : y0;
    x1 = x1 > card->screen_w ? card->screen_w & ~1 : x1;
    y1 = y1 > card->screen_h ? card->screen_h & ~1 : y1;
    return (eyes_rect_t){(int16_t)x0, (int16_t)y0, (int16_t)(x1 > x0 ? x1 - x0 : 0),
                         (int16_t)(y1 > y0 ? y1 - y0 : 0)};
}

/* The nearest value a bar takes: a step, or a bound of its own that is no step, so that it
 * reaches both its ends whatever they are. */
static int step_value(const layer_card_t *card, const layer_card_bar_state_t *bar, int value)
{
    const int step = card->cfg.bar_step;
    value = within(value, bar->lowest, bar->highest);
    const int stepped = (value + step / 2) / step * step;
    /* A step beyond a bound is farther than that bound: the value never leaves them. */
    const int bound = value - bar->lowest < bar->highest - value ? bar->lowest : bar->highest;
    return abs(value - bound) < abs(value - stepped) ? bound : stepped;
}

/* The room across between two heights: the screen's width, or on a round screen the disc's chord
 * at whichever of them is farther from its middle (the narrowest of the lines between). */
static int room_between(const layer_card_t *card, int top, int bottom)
{
    if (!card->cfg.round) {
        return card->screen_w;
    }
    const int side = card->screen_w < card->screen_h ? card->screen_w : card->screen_h;
    const float radius = 0.5f * (float)side;
    const float middle = 0.5f * (float)card->screen_h;
    const float far = fmaxf(fabsf((float)top - middle), fabsf((float)bottom - middle));
    return (int)(2.0f * sqrtf(fmaxf(radius * radius - far * far, 0.0f)));
}

/* --- The two dots that say the page ---------------------------------------------------------- */

/* The middle of a page's dot: the two side by side at the bottom, in the middle of the screen. */
static int page_dot_x(const layer_card_t *card, int page)
{
    const int half = card->cfg.page_dot_gap_px / 2;
    return card->screen_w / 2 + (page == LAYER_CARD_ROWS ? -half : half);
}

static int page_dot_y(const layer_card_t *card)
{
    return card->screen_h - card->cfg.page_dot_bottom_px;
}

/* What the dots light: nothing when there is one page, with no other to tell. */
static eyes_rect_t page_dots_box(const layer_card_t *card)
{
    if (card->bar_count <= 0) {
        return (eyes_rect_t){0, 0, 0, 0};
    }
    const int reach = card->cfg.page_dot_px + 1;
    const int left = page_dot_x(card, LAYER_CARD_ROWS) - reach;
    const int right = page_dot_x(card, LAYER_CARD_BARS) + reach;
    return (eyes_rect_t){(int16_t)left, (int16_t)(page_dot_y(card) - reach),
                         (int16_t)(right - left), (int16_t)(2 * reach)};
}

/* A disc of `light` into a band: what it covers is lit at least that much. */
static void draw_disc(float cx, float cy, float radius, float light, const eyes_rect_t *band,
                      uint8_t *coverage, int stride)
{
    const int reach = (int)ceilf(radius) + 1;
    int x0 = (int)floorf(cx) - reach;
    int x1 = (int)ceilf(cx) + reach;
    int y0 = (int)floorf(cy) - reach;
    int y1 = (int)ceilf(cy) + reach;
    x0 = x0 > band->x ? x0 : band->x;
    y0 = y0 > band->y ? y0 : band->y;
    x1 = x1 < band->x + band->w ? x1 : band->x + band->w;
    y1 = y1 < band->y + band->h ? y1 : band->y + band->h;
    for (int y = y0; y < y1; y++) {
        const float dy = (float)y + 0.5f - cy;
        uint8_t *row = coverage + (size_t)(y - band->y) * (size_t)stride;
        for (int x = x0; x < x1; x++) {
            const float dx = (float)x + 0.5f - cx;
            const float disc = fminf(fmaxf(radius + 0.5f - sqrtf(dx * dx + dy * dy), 0.0f), 1.0f);
            const unsigned lit = (unsigned)lroundf(disc * light);
            if (lit > row[x - band->x]) {
                row[x - band->x] = (uint8_t)lit;
            }
        }
    }
}

/* The page shown is the lit dot; the other, as dim as a bar's empty track. */
static void draw_page_dots(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                           int stride)
{
    if (card->bar_count <= 0) {
        return;
    }
    for (int page = 0; page < PAGE_COUNT; page++) {
        const float light = page == (int)card->page ? 255.0f : (float)card->cfg.track_light;
        draw_disc((float)page_dot_x(card, page), (float)page_dot_y(card),
                  (float)card->cfg.page_dot_px, light, band, coverage, stride);
    }
}

/* --- Laying out its two pages ---------------------------------------------------------------- */

/* The rows, alone on their page and centred there. Two columns: labels ending on one line, values
 * starting on another; a label takes a little more than half the widest row's room at most. Each
 * row keeps within its own room (on a round screen, the disc's chord along it, wider in the
 * middle than at the top): the line between the columns moves right as far as a label needs, and
 * a value too long for its row gives way in that row alone. On a rectangle every row has the same
 * room: nothing moves. */
static void lay_out_rows(layer_card_t *card, const layer_card_row_t *rows, int count)
{
    const text_font_t *font = card->font;
    const layer_card_config_t *cfg = &card->cfg;
    const int line = font->ascent + font->descent;
    const int rows_block = (count - 1) * cfg->row_px + line;
    card->first_baseline = (card->screen_h - rows_block) / 2 + font->ascent;
    int row_x0[LAYER_CARD_MAX_ROWS];
    int row_x1[LAYER_CARD_MAX_ROWS];
    int widest = 0;
    for (int r = 0; r < count; r++) {
        const int baseline = card->first_baseline + r * cfg->row_px;
        const int room = room_between(card, baseline - font->ascent, baseline + font->descent);
        row_x0[r] = (card->screen_w - room) / 2 + cfg->margin_px;
        row_x1[r] = card->screen_w - row_x0[r];
        widest = row_x1[r] - row_x0[r] > widest ? row_x1[r] - row_x0[r] : widest;
    }
    const int label_limit = widest * 11 / 20;
    int label_widths[LAYER_CARD_MAX_ROWS];
    int labels_w = 0;
    for (int r = 0; r < count; r++) {
        label_widths[r] = text_fit(font, rows[r].label, label_limit, card->rows[r].label,
                                   sizeof(card->rows[r].label));
        labels_w = label_widths[r] > labels_w ? label_widths[r] : labels_w;
    }
    const int value_limit = widest - labels_w - cfg->gap_px;
    int value_widths[LAYER_CARD_MAX_ROWS];
    int values_w = 0;
    for (int r = 0; r < count; r++) {
        value_widths[r] = text_fit(font, rows[r].value, value_limit, card->rows[r].value,
                                   sizeof(card->rows[r].value));
        values_w = value_widths[r] > values_w ? value_widths[r] : values_w;
    }
    int split = (card->screen_w - (labels_w + cfg->gap_px + values_w)) / 2 + labels_w;
    for (int r = 0; r < count; r++) {
        split = row_x0[r] + label_widths[r] > split ? row_x0[r] + label_widths[r] : split;
    }
    card->value_x = split + cfg->gap_px;
    eyes_rect_t ink = page_dots_box(card);
    for (int r = 0; r < count; r++) {
        if (card->value_x + value_widths[r] > row_x1[r]) {
            value_widths[r] = text_fit(font, rows[r].value, row_x1[r] - card->value_x,
                                       card->rows[r].value, sizeof(card->rows[r].value));
        }
        card->label_x[r] = split - label_widths[r];
        const int baseline = card->first_baseline + r * cfg->row_px;
        ink = join(ink, text_ink(font, card->rows[r].label, card->label_x[r], baseline));
        ink = join(ink, text_ink(font, card->rows[r].value, card->value_x, baseline));
    }
    card->count = count;
    card->rows_box = even_inside(card, ink);
}

/* The bars, alone on their page and centred there, one under the other: each its line of text,
 * then its track. They are as long as each other, so that the same slide moves each by as much:
 * across the room the whole of them has (on a round screen, the disc's chord along the top of
 * the first and the bottom of the last, the shortest there is between). */
static void lay_out_bars(layer_card_t *card)
{
    const text_font_t *font = card->font;
    const layer_card_config_t *cfg = &card->cfg;
    const int bar_h = font->ascent + font->descent + LINE_TO_KNOB_PX + 2 * cfg->knob_px;
    const int pitch = bar_h + cfg->bar_gap_px;
    const int block = card->bar_count * pitch - cfg->bar_gap_px;
    const int top = (card->screen_h - block) / 2;
    const int inset =
        (card->screen_w - room_between(card, top - 2, top + block + 2)) / 2 + cfg->bar_margin_px;
    eyes_rect_t ink = page_dots_box(card);
    for (int b = 0; b < card->bar_count; b++) {
        layer_card_bar_state_t *bar = &card->bars[b];
        const int bar_top = top + b * pitch - 2;
        bar->baseline = bar_top + 2 + font->ascent;
        bar->track_y = bar->baseline + font->descent + LINE_TO_KNOB_PX + cfg->knob_px;
        bar->track_x0 = inset + cfg->knob_px;
        bar->track_x1 = card->screen_w - inset - cfg->knob_px;
        bar->box = even_inside(card, (eyes_rect_t){(int16_t)(inset - 2), (int16_t)bar_top,
                                                   (int16_t)(card->screen_w - 2 * inset + 4),
                                                   (int16_t)(bar_h + 4)});
        ink = join(ink, bar->box);
    }
    card->bars_box = even_inside(card, ink);
}

/* What a bar is given: its name, how its value is written, its bounds read as what they can be
 * (within the whole scale, the lowest no higher than the highest), and its value within them. The
 * bar a finger is moving keeps the finger's. */
static void take_bar(layer_card_t *card, int index, const layer_card_bar_t *given)
{
    layer_card_bar_state_t *bar = &card->bars[index];
    bar->highest = given->highest > 0 && given->highest < BAR_FULL ? given->highest : BAR_FULL;
    bar->lowest = within(given->lowest, 0, bar->highest);
    const bool under_a_finger = card->touch_bar == index;
    bar->value = step_value(card, bar, under_a_finger ? bar->value : given->value);
    strncpy(bar->label, given->label, sizeof(bar->label) - 1);
    bar->label[sizeof(bar->label) - 1] = '\0';
    strncpy(bar->pattern, given->pattern, sizeof(bar->pattern) - 1);
    bar->pattern[sizeof(bar->pattern) - 1] = '\0';
}

static eyes_rect_t page_box(const layer_card_t *card)
{
    return card->page == LAYER_CARD_BARS ? card->bars_box : card->rows_box;
}

void layer_card_show(layer_card_t *card, const layer_card_row_t *rows, int count,
                     const layer_card_bar_t *bars, int bar_count)
{
    if (rows == NULL || count <= 0) {
        return;
    }
    const eyes_rect_t before = card->box;
    card->bar_count = bars == NULL ? 0 : within(bar_count, 0, LAYER_CARD_MAX_BARS);
    if (card->touch_bar >= card->bar_count) {
        /* The bar under the finger is no more: the finger has none, and nothing of it to take. */
        card->bars[card->touch_bar].moved = false;
        card->touch_bar = -1;
    }
    for (int b = 0; b < card->bar_count; b++) {
        take_bar(card, b, &bars[b]);
    }
    if (card->bar_count == 0) {
        /* No bar, no page of bars: one it was on, or turning to, is its rows again. */
        card->page = LAYER_CARD_ROWS;
        card->phase = card->phase == LAYER_CARD_TURNING ? LAYER_CARD_ON : card->phase;
    }
    lay_out_rows(card, rows, count < LAYER_CARD_MAX_ROWS ? count : LAYER_CARD_MAX_ROWS);
    lay_out_bars(card);
    card->box = page_box(card);
    switch (card->phase) {
    case LAYER_CARD_OFF:
        card->phase = LAYER_CARD_DARKENING;
        card->phase_ms = 0.0f;
        card->page = LAYER_CARD_ROWS; /* it comes on its rows */
        card->box = card->rows_box;
        card->touching = false;
        card->touch_bar = -1;
        for (int b = 0; b < LAYER_CARD_MAX_BARS; b++) {
            card->bars[b].moved = false;
            card->bars[b].redraw = false;
        }
        break;
    case LAYER_CARD_DARKENING:
    case LAYER_CARD_TURNING:
        break; /* what it is given will be there when the dark is */
    case LAYER_CARD_ON:
    case LAYER_CARD_LEAVING:
        /* Shown again: it stays its whole time again on the page it is on, what it is given
         * where what it showed was; closed before, it is wanted again. */
        card->phase = LAYER_CARD_ON;
        card->phase_ms = 0.0f;
        card->closing = false;
        card->changed = true;
        card->box = join(before, card->box);
        break;
    }
}

void layer_card_update(layer_card_t *card, float dt_ms, bool panel_dark)
{
    card->phase_ms += dt_ms > 0.0f ? dt_ms : 0.0f;
    const bool dark_or_waited = panel_dark || card->phase_ms >= card->cfg.dark_wait_ms;
    switch (card->phase) {
    case LAYER_CARD_OFF:
        break;
    case LAYER_CARD_DARKENING:
        if (dark_or_waited) {
            card->phase = LAYER_CARD_ON;
            card->phase_ms = 0.0f;
            card->redraw_all = true;
        }
        break;
    case LAYER_CARD_ON:
        if (card->touching) {
            card->phase_ms = 0.0f; /* in use: its time starts when the finger lifts */
        } else if (card->phase_ms >= card->cfg.hold_ms) {
            card->phase = LAYER_CARD_LEAVING;
            card->phase_ms = 0.0f;
        }
        break;
    case LAYER_CARD_TURNING:
        if (dark_or_waited) {
            card->page = LAYER_CARD_BARS;
            card->box = card->bars_box;
            card->phase = LAYER_CARD_ON;
            card->phase_ms = 0.0f;
            card->redraw_all = true;
        }
        break;
    case LAYER_CARD_LEAVING:
        if (dark_or_waited) {
            card->phase = LAYER_CARD_OFF;
            card->phase_ms = 0.0f;
            card->redraw_all = true;
            card->changed = false;
            for (int b = 0; b < LAYER_CARD_MAX_BARS; b++) {
                card->bars[b].redraw = false;
            }
            card->touching = false;
            card->touch_bar = -1;
            card->closing = false;
        }
        break;
    }
}

/* --- The finger ------------------------------------------------------------------------------ */

/* The bar nearest a height: the first from anywhere above them, the last from anywhere below; -1
 * when there is none. */
static int nearest_bar(const layer_card_t *card, float y)
{
    if (card->bar_count <= 0) {
        return -1;
    }
    int nearest = 0;
    if (isfinite(y)) {
        for (int b = 1; b < card->bar_count; b++) {
            if (fabsf(y - (float)card->bars[b].track_y) <
                fabsf(y - (float)card->bars[nearest].track_y)) {
                nearest = b;
            }
        }
    }
    return nearest;
}

/* A finger on the card, wherever it lands: someone is using it. It stays (leaving, it comes
 * back). Landed on the bars, the one nearest will follow the finger from where it is: nothing
 * jumps. Landed on the rows, it has no bar, and will have none on the page it turns to. */
static void land(layer_card_t *card, float y)
{
    card->touching = true;
    card->phase = LAYER_CARD_ON;
    card->phase_ms = 0.0f;
    card->slide_known = false;
    card->touch_bar = card->page == LAYER_CARD_BARS ? nearest_bar(card, y) : -1;
    card->slide_value = card->touch_bar >= 0 ? (float)card->bars[card->touch_bar].value : 0.0f;
}

/* The finger is off: what it moved a bar to is to take. */
static void lift(layer_card_t *card)
{
    if (card->touch_bar >= 0) {
        layer_card_bar_state_t *bar = &card->bars[card->touch_bar];
        bar->to_take = bar->to_take || bar->moved;
        bar->moved = false;
    }
    card->touching = false;
    card->touch_bar = -1;
}

/* The bar the finger landed nearest follows how far it has gone since its last place; a finger
 * that landed on the rows has none. The bar's length is its whole range; past an end, the way
 * gone is not owed back. Kept between two steps, so that small moves add up. */
static void move_its_bar(layer_card_t *card, float x)
{
    if (card->touch_bar < 0) {
        return;
    }
    layer_card_bar_state_t *bar = &card->bars[card->touch_bar];
    const float span = (float)(bar->track_x1 - bar->track_x0);
    if (!(span > 0.0f)) {
        return;
    }
    const float range = (float)(bar->highest - bar->lowest);
    card->slide_value = fminf(fmaxf(card->slide_value + (x - card->slide_x) / span * range,
                                    (float)bar->lowest),
                              (float)bar->highest);
    card->slide_x = x;
    const int value = step_value(card, bar, (int)lroundf(card->slide_value));
    if (value != bar->value) {
        bar->value = value;
        bar->moved = true;
        bar->redraw = true;
    }
}

bool layer_card_finger(layer_card_t *card, bool down, float x, float y)
{
    if (!layer_card_hides_face(card)) {
        card->touching = false;
        card->touch_bar = -1;
        return false;
    }
    if (card->closing) {
        return true; /* closed: the touch is still its, and changes nothing */
    }
    if (!down) {
        lift(card);
        return true;
    }
    if (card->phase == LAYER_CARD_TURNING) {
        /* Down while the page turns: the finger that turned it, or one put on rows that are
         * going. It is the card's and holds it there, without landing: it has no bar on the
         * page that comes, and does not call the rows back. */
        card->touching = true;
        return true;
    }
    if (!card->touching) {
        land(card, y);
    }
    if (!isfinite(x)) {
        return true;
    }
    if (!card->slide_known) {
        card->slide_known = true;
        card->slide_x = x;
        return true;
    }
    move_its_bar(card, x);
    return true;
}

bool layer_card_bar_moving(const layer_card_t *card, int index, int *value)
{
    if (index < 0 || card->touch_bar != index || !card->bars[index].moved) {
        return false;
    }
    *value = card->bars[index].value;
    return true;
}

bool layer_card_take_bar(layer_card_t *card, int index, int *value)
{
    if (index < 0 || index >= LAYER_CARD_MAX_BARS || !card->bars[index].to_take) {
        return false;
    }
    card->bars[index].to_take = false;
    *value = card->bars[index].value;
    return true;
}

/* Whether going on turns the page: its rows are there, or still there with their time up, it has
 * bars to turn to, and it was not asked away. */
static bool has_a_page_to_turn_to(const layer_card_t *card)
{
    return (card->phase == LAYER_CARD_ON || card->phase == LAYER_CARD_LEAVING) &&
           card->page == LAYER_CARD_ROWS && card->bar_count > 0 && !card->closing;
}

void layer_card_next(layer_card_t *card)
{
    if (has_a_page_to_turn_to(card)) {
        /* A finger on its rows stays the card's, and has no bar on the page that comes. */
        card->phase = LAYER_CARD_TURNING;
        card->phase_ms = 0.0f;
        return;
    }
    switch (card->phase) {
    case LAYER_CARD_OFF:
    case LAYER_CARD_LEAVING:
        break; /* none there, or going already */
    case LAYER_CARD_DARKENING:
        /* Not there yet: it does not come, and the panel comes back to the face. */
        card->phase = LAYER_CARD_OFF;
        card->phase_ms = 0.0f;
        break;
    case LAYER_CARD_ON:
    case LAYER_CARD_TURNING:
        /* Away from its last page, or from one that was only turning. A finger still on it is
         * done with it: what it moved a bar to is kept, as if it had lifted, and the rest of its
         * touch no longer holds the card nor moves anything. */
        lift(card);
        card->phase = LAYER_CARD_LEAVING;
        card->phase_ms = 0.0f;
        card->closing = true;
        break;
    }
}

layer_card_phase_t layer_card_phase(const layer_card_t *card)
{
    return card->phase;
}

bool layer_card_wants_dark(const layer_card_t *card)
{
    return card->phase == LAYER_CARD_DARKENING || card->phase == LAYER_CARD_TURNING ||
           card->phase == LAYER_CARD_LEAVING;
}

bool layer_card_hides_face(const layer_card_t *card)
{
    return card->phase == LAYER_CARD_ON || card->phase == LAYER_CARD_TURNING ||
           card->phase == LAYER_CARD_LEAVING;
}

bool layer_card_redraw_all(const layer_card_t *card)
{
    return card->redraw_all;
}

int layer_card_dirty(const layer_card_t *card, eyes_rect_t out[2])
{
    if (card->redraw_all || !layer_card_hides_face(card)) {
        return 0;
    }
    if (card->changed && card->box.w > 0 && card->box.h > 0) {
        out[0] = card->box;
        return 1;
    }
    int count = 0;
    for (int b = 0; b < card->bar_count && count < 2; b++) {
        if (card->bars[b].redraw) {
            out[count++] = card->bars[b].box;
        }
    }
    return count;
}

void layer_card_presented(layer_card_t *card)
{
    card->redraw_all = false;
    card->changed = false;
    for (int b = 0; b < LAYER_CARD_MAX_BARS; b++) {
        card->bars[b].redraw = false;
    }
}

/* --- Drawing --------------------------------------------------------------------------------- */

static bool crosses(const eyes_rect_t *band, const eyes_rect_t *box)
{
    return band->x < box->x + box->w && band->x + band->w > box->x &&
           band->y < box->y + box->h && band->y + band->h > box->y;
}

/* A bar's track: a capsule along the bar, lit up to the knob, dim beyond. Each step of a bar
 * redraws it under the finger, so only what it can light is looked at (half its height, and the
 * softness of its edge, round its line), and a pixel's distance to the line is a root only past
 * its two ends: along it, it is how far above or below the pixel is. */
static void draw_track(const layer_card_t *card, const layer_card_bar_state_t *bar, float knob_x,
                       const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    const float half = 0.5f * (float)card->cfg.track_px;
    const int reach = (int)ceilf(half) + 1;
    int x0 = bar->track_x0 - reach;
    int x1 = bar->track_x1 + reach;
    int y0 = bar->track_y - reach;
    int y1 = bar->track_y + reach;
    x0 = x0 > band->x ? x0 : band->x;
    y0 = y0 > band->y ? y0 : band->y;
    x1 = x1 < band->x + band->w ? x1 : band->x + band->w;
    y1 = y1 < band->y + band->h ? y1 : band->y + band->h;
    for (int y = y0; y < y1; y++) {
        const float dy = (float)y + 0.5f - (float)bar->track_y;
        uint8_t *row = coverage + (size_t)(y - band->y) * (size_t)stride;
        for (int x = x0; x < x1; x++) {
            const float px = (float)x + 0.5f;
            const float dx = px < (float)bar->track_x0   ? (float)bar->track_x0 - px
                             : px > (float)bar->track_x1 ? px - (float)bar->track_x1
                                                         : 0.0f;
            const float away = dx > 0.0f ? sqrtf(dx * dx + dy * dy) : fabsf(dy);
            const float track = fminf(fmaxf(half + 0.5f - away, 0.0f), 1.0f);
            const float light = px <= knob_x ? 255.0f : (float)card->cfg.track_light;
            const unsigned lit = (unsigned)lroundf(track * light);
            if (lit > row[x - band->x]) {
                row[x - band->x] = (uint8_t)lit;
            }
        }
    }
}

/* A bar: its line of text, then its track, filled up to the knob, and the knob. */
static void draw_bar(const layer_card_t *card, const layer_card_bar_state_t *bar,
                     const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    const layer_card_config_t *cfg = &card->cfg;
    const int left = bar->track_x0 - cfg->knob_px;
    const int right = bar->track_x1 + cfg->knob_px;
    text_draw(card->font, bar->label, left, bar->baseline, cfg->label_light, band, coverage,
              stride);
    char value[LAYER_CARD_MAX_BYTES];
    texts_with_number(bar->pattern, bar->value, value, sizeof(value));
    text_draw(card->font, value, right - text_width(card->font, value), bar->baseline, 255, band,
              coverage, stride);

    /* The knob goes from one end of the track to the other over the bar's range; a bar of one
     * value is full. */
    const int range = bar->highest - bar->lowest;
    const float share = range > 0 ? (float)(bar->value - bar->lowest) / (float)range : 1.0f;
    const float knob_x = (float)bar->track_x0 + share * (float)(bar->track_x1 - bar->track_x0);
    draw_track(card, bar, knob_x, band, coverage, stride);
    draw_disc(knob_x, (float)bar->track_y, (float)cfg->knob_px, 255.0f, band, coverage, stride);
}

static void draw_rows(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                      int stride)
{
    for (int r = 0; r < card->count; r++) {
        const int baseline = card->first_baseline + r * card->cfg.row_px;
        text_draw(card->font, card->rows[r].label, card->label_x[r], baseline,
                  card->cfg.label_light, band, coverage, stride);
        text_draw(card->font, card->rows[r].value, card->value_x, baseline, 255, band, coverage,
                  stride);
    }
}

void layer_card_draw(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                     int stride)
{
    if (!layer_card_hides_face(card) || !crosses(band, &card->box)) {
        return;
    }
    if (card->page == LAYER_CARD_ROWS) {
        draw_rows(card, band, coverage, stride);
    } else {
        for (int b = 0; b < card->bar_count; b++) {
            if (crosses(band, &card->bars[b].box)) {
                draw_bar(card, &card->bars[b], band, coverage, stride);
            }
        }
    }
    draw_page_dots(card, band, coverage, stride);
}
