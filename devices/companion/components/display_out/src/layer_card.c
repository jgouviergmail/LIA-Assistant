/* display_out - the status card (see layer_card.h). */
#include "display_out/layer_card.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "texts/texts.h"

/** Between the volume's line of text and its knob's top. */
#define LINE_TO_KNOB_PX 4

void layer_card_config_default(layer_card_config_t *cfg)
{
    *cfg = (layer_card_config_t){
        .hold_ms = (float)DISPLAY_CARD_HOLD_MS,
        .dark_wait_ms = (float)DISPLAY_CARD_DARK_WAIT_MS,
        .row_px = DISPLAY_CARD_ROW_PX,
        .gap_px = DISPLAY_CARD_GAP_PX,
        .margin_px = DISPLAY_CARD_MARGIN_PX,
        .label_light = DISPLAY_CARD_LABEL_LIGHT,
        .volume_step = DISPLAY_CARD_VOLUME_STEP,
        .bar_margin_px = DISPLAY_CARD_BAR_MARGIN_PX,
        .bar_gap_px = DISPLAY_CARD_BAR_GAP_PX,
        .track_px = DISPLAY_CARD_TRACK_PX,
        .knob_px = DISPLAY_CARD_KNOB_PX,
        .track_light = DISPLAY_CARD_TRACK_LIGHT,
    };
}

void layer_card_init(layer_card_t *card, const layer_card_config_t *cfg, const text_font_t *font,
                     int screen_w, int screen_h)
{
    memset(card, 0, sizeof(*card));
    card->cfg = *cfg;
    card->cfg.hold_ms = fmaxf(card->cfg.hold_ms, 0.0f);
    card->cfg.dark_wait_ms = fmaxf(card->cfg.dark_wait_ms, 1.0f);
    card->cfg.row_px = card->cfg.row_px < 1 ? 1 : card->cfg.row_px;
    card->cfg.volume_step = card->cfg.volume_step < 1 ? 1 : card->cfg.volume_step;
    card->font = font;
    card->screen_w = screen_w;
    card->screen_h = screen_h;
    card->phase = LAYER_CARD_OFF;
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

/* The nearest step, within 0..100. */
static int step_volume(const layer_card_t *card, int volume)
{
    const int step = card->cfg.volume_step;
    volume = volume < 0 ? 0 : volume > 100 ? 100 : volume;
    const int stepped = (volume + step / 2) / step * step;
    return stepped > 100 ? 100 : stepped;
}

/* Two columns of rows, centred together: labels ending on one line, values starting on
 * another; a label takes a little more than half the room at most. Under them, when there is
 * one, the volume: its line of text, then its bar across the screen. The whole is centred. */
static void lay_out(layer_card_t *card, const layer_card_row_t *rows, int count)
{
    const text_font_t *font = card->font;
    const layer_card_config_t *cfg = &card->cfg;
    const int available = card->screen_w - 2 * cfg->margin_px;
    const int label_limit = available * 11 / 20;
    int label_widths[LAYER_CARD_MAX_ROWS];
    int labels_w = 0;
    for (int r = 0; r < count; r++) {
        label_widths[r] = text_fit(font, rows[r].label, label_limit, card->rows[r].label,
                                   sizeof(card->rows[r].label));
        labels_w = label_widths[r] > labels_w ? label_widths[r] : labels_w;
    }
    const int value_limit = available - labels_w - cfg->gap_px;
    int values_w = 0;
    for (int r = 0; r < count; r++) {
        const int w = text_fit(font, rows[r].value, value_limit, card->rows[r].value,
                               sizeof(card->rows[r].value));
        values_w = w > values_w ? w : values_w;
    }
    const int left = (card->screen_w - (labels_w + cfg->gap_px + values_w)) / 2;
    card->value_x = left + labels_w + cfg->gap_px;
    const int line = font->ascent + font->descent;
    const int rows_block = (count - 1) * cfg->row_px + line;
    const int volume_block =
        card->has_volume ? cfg->bar_gap_px + line + LINE_TO_KNOB_PX + 2 * cfg->knob_px : 0;
    const int top = (card->screen_h - rows_block - volume_block) / 2;
    card->first_baseline = top + font->ascent;
    eyes_rect_t ink = {0, 0, 0, 0};
    for (int r = 0; r < count; r++) {
        card->label_x[r] = left + labels_w - label_widths[r];
        const int baseline = card->first_baseline + r * cfg->row_px;
        ink = join(ink, text_ink(font, card->rows[r].label, card->label_x[r], baseline));
        ink = join(ink, text_ink(font, card->rows[r].value, card->value_x, baseline));
    }
    card->count = count;
    if (card->has_volume) {
        card->volume_baseline = top + rows_block + cfg->bar_gap_px + font->ascent;
        card->track_y = card->volume_baseline + font->descent + LINE_TO_KNOB_PX + cfg->knob_px;
        card->track_x0 = cfg->bar_margin_px + cfg->knob_px;
        card->track_x1 = card->screen_w - cfg->bar_margin_px - cfg->knob_px;
        const int box_top = card->volume_baseline - font->ascent - 2;
        card->volume_box = even_inside(
            card, (eyes_rect_t){(int16_t)(cfg->bar_margin_px - 2), (int16_t)box_top,
                                (int16_t)(card->screen_w - 2 * cfg->bar_margin_px + 4),
                                (int16_t)(card->track_y + cfg->knob_px + 2 - box_top)});
        ink = join(ink, card->volume_box);
    }
    card->box = even_inside(card, ink);
}

void layer_card_show(layer_card_t *card, const layer_card_row_t *rows, int count,
                     const layer_card_volume_t *volume)
{
    if (rows == NULL || count <= 0) {
        return;
    }
    const eyes_rect_t before = card->box;
    card->has_volume = volume != NULL;
    if (volume != NULL) {
        if (!card->touching) {
            card->volume = step_volume(card, volume->value);
        }
        strncpy(card->volume_label, volume->label, sizeof(card->volume_label) - 1);
        card->volume_label[sizeof(card->volume_label) - 1] = '\0';
        strncpy(card->volume_pattern, volume->pattern, sizeof(card->volume_pattern) - 1);
        card->volume_pattern[sizeof(card->volume_pattern) - 1] = '\0';
    }
    lay_out(card, rows, count < LAYER_CARD_MAX_ROWS ? count : LAYER_CARD_MAX_ROWS);
    switch (card->phase) {
    case LAYER_CARD_OFF:
        card->phase = LAYER_CARD_DARKENING;
        card->phase_ms = 0.0f;
        card->touching = false;
        card->volume_moved = false;
        card->volume_redraw = false;
        break;
    case LAYER_CARD_DARKENING:
        break; /* the new rows will be there when it comes */
    case LAYER_CARD_ON:
    case LAYER_CARD_LEAVING:
        /* Shown again: it stays its whole time again, its new rows where the old ones were. */
        card->phase = LAYER_CARD_ON;
        card->phase_ms = 0.0f;
        card->rows_changed = true;
        card->box = join(before, card->box);
        break;
    }
}

void layer_card_update(layer_card_t *card, float dt_ms, bool panel_dark)
{
    card->phase_ms += dt_ms > 0.0f ? dt_ms : 0.0f;
    switch (card->phase) {
    case LAYER_CARD_OFF:
        break;
    case LAYER_CARD_DARKENING:
        if (panel_dark || card->phase_ms >= card->cfg.dark_wait_ms) {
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
    case LAYER_CARD_LEAVING:
        if (panel_dark || card->phase_ms >= card->cfg.dark_wait_ms) {
            card->phase = LAYER_CARD_OFF;
            card->phase_ms = 0.0f;
            card->redraw_all = true;
            card->rows_changed = false;
            card->volume_redraw = false;
            card->touching = false;
        }
        break;
    }
}

bool layer_card_finger(layer_card_t *card, bool down, float x, float y)
{
    (void)y; /* a slide anywhere on the card: only how far it goes sideways counts */
    if (!layer_card_hides_face(card)) {
        card->touching = false;
        return false;
    }
    if (!down) {
        if (card->touching) {
            card->touching = false;
            card->volume_to_take = card->volume_to_take || card->volume_moved;
            card->volume_moved = false;
        }
        return true;
    }
    if (!card->touching) {
        /* A finger on the card, wherever it lands: someone is using it. It stays (leaving, it
         * comes back), and the volume will follow the finger from where it is: nothing jumps. */
        card->touching = true;
        card->phase = LAYER_CARD_ON;
        card->phase_ms = 0.0f;
        card->slide_known = false;
        card->slide_volume = (float)card->volume;
    }
    const float span = (float)(card->track_x1 - card->track_x0);
    if (!card->has_volume || !isfinite(x) || !(span > 0.0f)) {
        return true;
    }
    if (!card->slide_known) {
        card->slide_known = true;
        card->slide_x = x;
        return true;
    }
    /* The bar's length is the whole range; past an end, the way gone is not owed back. Kept
     * between two steps, so that small moves add up. */
    card->slide_volume =
        fminf(fmaxf(card->slide_volume + (x - card->slide_x) / span * 100.0f, 0.0f), 100.0f);
    card->slide_x = x;
    const int volume = step_volume(card, (int)lroundf(card->slide_volume));
    if (volume != card->volume) {
        card->volume = volume;
        card->volume_moved = true;
        card->volume_redraw = true;
    }
    return true;
}

bool layer_card_take_volume(layer_card_t *card, int *volume)
{
    if (!card->volume_to_take) {
        return false;
    }
    card->volume_to_take = false;
    *volume = card->volume;
    return true;
}

layer_card_phase_t layer_card_phase(const layer_card_t *card)
{
    return card->phase;
}

bool layer_card_wants_dark(const layer_card_t *card)
{
    return card->phase == LAYER_CARD_DARKENING || card->phase == LAYER_CARD_LEAVING;
}

bool layer_card_hides_face(const layer_card_t *card)
{
    return card->phase == LAYER_CARD_ON || card->phase == LAYER_CARD_LEAVING;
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
    int count = 0;
    if (card->rows_changed && card->box.w > 0 && card->box.h > 0) {
        out[count++] = card->box;
    } else if (card->volume_redraw && card->has_volume) {
        out[count++] = card->volume_box;
    }
    return count;
}

void layer_card_presented(layer_card_t *card)
{
    card->redraw_all = false;
    card->rows_changed = false;
    card->volume_redraw = false;
}

static bool crosses(const eyes_rect_t *band, const eyes_rect_t *box)
{
    return band->x < box->x + box->w && band->x + band->w > box->x &&
           band->y < box->y + box->h && band->y + band->h > box->y;
}

/* The volume: its line of text, then its track, filled up to the knob, and the knob. */
static void draw_volume(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                        int stride)
{
    const layer_card_config_t *cfg = &card->cfg;
    const int left = cfg->bar_margin_px;
    const int right = card->screen_w - cfg->bar_margin_px;
    text_draw(card->font, card->volume_label, left, card->volume_baseline, cfg->label_light, band,
              coverage, stride);
    char value[LAYER_CARD_MAX_BYTES];
    texts_with_number(card->volume_pattern, card->volume, value, sizeof(value));
    text_draw(card->font, value, right - text_width(card->font, value), card->volume_baseline,
              255, band, coverage, stride);

    const float half = 0.5f * (float)cfg->track_px;
    const float knob = (float)cfg->knob_px;
    const float knob_x = (float)card->track_x0 +
                         (float)card->volume / 100.0f * (float)(card->track_x1 - card->track_x0);
    int x0 = card->track_x0 - cfg->knob_px - 1;
    int x1 = card->track_x1 + cfg->knob_px + 1;
    int y0 = card->track_y - cfg->knob_px - 1;
    int y1 = card->track_y + cfg->knob_px + 1;
    x0 = x0 > band->x ? x0 : band->x;
    y0 = y0 > band->y ? y0 : band->y;
    x1 = x1 < band->x + band->w ? x1 : band->x + band->w;
    y1 = y1 < band->y + band->h ? y1 : band->y + band->h;
    for (int y = y0; y < y1; y++) {
        const float dy = (float)y + 0.5f - (float)card->track_y;
        uint8_t *row = coverage + (size_t)(y - band->y) * (size_t)stride;
        for (int x = x0; x < x1; x++) {
            const float px = (float)x + 0.5f;
            /* The track: a capsule along the bar, filled up to the knob, dim beyond. */
            const float dx = px < (float)card->track_x0   ? (float)card->track_x0 - px
                             : px > (float)card->track_x1 ? px - (float)card->track_x1
                                                          : 0.0f;
            const float track = fminf(fmaxf(half + 0.5f - sqrtf(dx * dx + dy * dy), 0.0f), 1.0f);
            const float light = px <= knob_x ? 255.0f : (float)cfg->track_light;
            /* The knob: a disc at the value. */
            const float kx = px - knob_x;
            const float disc = fminf(fmaxf(knob + 0.5f - sqrtf(kx * kx + dy * dy), 0.0f), 1.0f);
            const unsigned lit = (unsigned)lroundf(fmaxf(track * light, disc * 255.0f));
            if (lit > row[x - band->x]) {
                row[x - band->x] = (uint8_t)lit;
            }
        }
    }
}

void layer_card_draw(const layer_card_t *card, const eyes_rect_t *band, uint8_t *coverage,
                     int stride)
{
    if (!layer_card_hides_face(card) || !crosses(band, &card->box)) {
        return;
    }
    for (int r = 0; r < card->count; r++) {
        const int baseline = card->first_baseline + r * card->cfg.row_px;
        text_draw(card->font, card->rows[r].label, card->label_x[r], baseline,
                  card->cfg.label_light, band, coverage, stride);
        text_draw(card->font, card->rows[r].value, card->value_x, baseline, 255, band, coverage,
                  stride);
    }
    if (card->has_volume && crosses(band, &card->volume_box)) {
        draw_volume(card, band, coverage, stride);
    }
}
