/* sources: components/inputs/src */
/* One button: bounces filtered, short and long presses, nothing for a half-meant one. Read
 * every 20 ms as the device does, every 5 ms where a bounce is played. */
#include "inputs/buttons.h"

#include <string.h>

#include "test.h"

static button_t s_button;

typedef struct {
    inputs_event_t event[16];
    uint32_t at_ms[16];
    int count;
} heard_t;

static heard_t s_heard;

static void start(inputs_button_t which)
{
    button_config_t cfg;
    button_config_default(&cfg, which);
    button_init(&s_button, which, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
}

static void read_at(uint32_t t_ms, bool pressed)
{
    inputs_event_t out;
    if (button_feed(&s_button, (uint64_t)t_ms * 1000u, pressed, &out) == 1 && s_heard.count < 16) {
        s_heard.event[s_heard.count] = out;
        s_heard.at_ms[s_heard.count] = t_ms;
        s_heard.count++;
    }
}

/* Read every `every` ms from `from` to `to`, at one level. */
static void hold(uint32_t from_ms, uint32_t to_ms, bool pressed, uint32_t every_ms)
{
    for (uint32_t t = from_ms; t < to_ms; t += every_ms) {
        read_at(t, pressed);
    }
}

static void a_quick_press_is_a_short_press_when_released(void)
{
    start(INPUTS_BUTTON_PWR);
    hold(0, 200, false, 20);
    hold(200, 400, true, 20);
    hold(400, 600, false, 20);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_SHORT);
    CHECK(s_heard.event[0].button == INPUTS_BUTTON_PWR);
    CHECK(s_heard.at_ms[0] >= 420 && s_heard.at_ms[0] <= 460);
}

static void bounces_make_one_press(void)
{
    start(INPUTS_BUTTON_BOOT);
    hold(0, 100, false, 5);
    /* The contact chatters for 20 ms each way. */
    for (uint32_t t = 100; t < 120; t += 5) {
        read_at(t, ((t / 5) & 1u) != 0u);
    }
    hold(120, 320, true, 5);
    for (uint32_t t = 320; t < 340; t += 5) {
        read_at(t, ((t / 5) & 1u) == 0u);
    }
    hold(340, 600, false, 5);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_SHORT);
}

static void a_glitch_shorter_than_the_debounce_is_nothing(void)
{
    start(INPUTS_BUTTON_PWR);
    hold(0, 100, false, 5);
    hold(100, 115, true, 5);
    hold(115, 500, false, 5);
    CHECK(s_heard.count == 0);
}

static void a_long_press_is_reported_while_held(void)
{
    start(INPUTS_BUTTON_PWR);
    hold(0, 100, false, 20);
    hold(100, 3000, true, 20);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_LONG);
    CHECK(s_heard.at_ms[0] >= 2100 && s_heard.at_ms[0] <= 2160);
    /* Releasing it says nothing more. */
    hold(3000, 3500, false, 20);
    CHECK(s_heard.count == 1);
}

static void boot_s_long_press_is_shorter(void)
{
    start(INPUTS_BUTTON_BOOT);
    hold(0, 100, false, 20);
    hold(100, 1200, true, 20);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_LONG);
    CHECK(s_heard.at_ms[0] >= 800 && s_heard.at_ms[0] <= 860);
}

static void a_half_meant_press_is_nothing(void)
{
    start(INPUTS_BUTTON_PWR);
    hold(0, 100, false, 20);
    hold(100, 1300, true, 20); /* 1.2 s: too long to be short, too short to be long */
    hold(1300, 1800, false, 20);
    CHECK(s_heard.count == 0);
}

static void a_press_that_was_long_is_never_also_short(void)
{
    /* Even where a long press is shorter than the longest short one. */
    const button_config_t cfg = {.debounce_ms = 30.0f, .short_max_ms = 600.0f, .long_ms = 400.0f};
    button_init(&s_button, INPUTS_BUTTON_BOOT, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
    hold(0, 100, false, 20);
    hold(100, 600, true, 20);
    hold(600, 900, false, 20);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_LONG);
}

static void a_button_held_at_start_waits_for_its_release(void)
{
    start(INPUTS_BUTTON_PWR);
    hold(0, 4000, true, 20); /* held since before the first reading */
    hold(4000, 4500, false, 20);
    CHECK(s_heard.count == 0);
    hold(4500, 4700, true, 20);
    hold(4700, 5000, false, 20);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_BUTTON_SHORT);
}

int main(void)
{
    RUN(a_quick_press_is_a_short_press_when_released);
    RUN(bounces_make_one_press);
    RUN(a_glitch_shorter_than_the_debounce_is_nothing);
    RUN(a_long_press_is_reported_while_held);
    RUN(boot_s_long_press_is_shorter);
    RUN(a_half_meant_press_is_nothing);
    RUN(a_press_that_was_long_is_never_also_short);
    RUN(a_button_held_at_start_waits_for_its_release);
    return test_summary("test_buttons");
}
