/* display_out - the face and its layers laid out for the screen's shape (see screen_layout.h). */
#include "display_out/screen_layout.h"

void screen_layout_for(bool round, eyes_config_t *eyes, layer_dot_config_t *dot,
                       layer_notice_config_t *notice, layer_card_config_t *card)
{
    if (!round) {
        return; /* the 1.8's rectangle: every default */
    }
    layer_dot_config_round(dot);
    layer_notice_config_round(notice);
    layer_card_config_round(card);
    eyes->screen_round = true;
    eyes->light_on_top = dot->top; /* the face looks for its light where the dot glows */
}
