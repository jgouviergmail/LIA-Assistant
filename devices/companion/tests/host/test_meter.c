/* sources: components/companion_app/src components/lia_client/src components/json_lite/src */
/* sources: components/eyes_core/src components/texts/src */
/* sources: components/voice_link/src */
/*
 * The person's meter on the device, as the page counts it (apps/web/src/lib/live/meter.ts): a
 * token-billed model priced from the provider's reports, a duration-billed one by the time awake,
 * never a partial figure; the ceiling; the line beside the clock and the vendor's bill, in the
 * person's language.
 */
#include <stdbool.h>
#include <string.h>

#include "companion_app/meter.h"
#include "test.h"

static meter_t meter;
static char line[64];

static const lia_rates_t TOKEN_RATES = {
    .unit = LIA_PRICE_PER_1M_TOKENS,
    .input = 0.5,
    .output = 2.0,
    .has_audio_input = true,
    .audio_input = 3.0,
    .has_audio_output = true,
    .audio_output = 12.0,
    .has_cached_input = true,
    .cached_input = 0.05,
    .usd_eur = 0.92,
};

static const lia_rates_t MINUTE_RATES = {
    .unit = LIA_PRICE_PER_AUDIO_MINUTE,
    .input = 0.02,
    .usd_eur = 0.92,
};

static const voice_usage_t REPORT = {
    .text_in = 40,
    .audio_in = 60,
    .cached_text_in = 10,
    .cached_audio_in = 60,
    .text_out = 10,
    .audio_out = 30,
    .thoughts = 5,
};

static void a_token_billed_model_is_priced_from_the_reports(void)
{
    meter_start(&meter, &TOKEN_RATES, false, 0.0);
    meter_add(&meter, &REPORT);
    double eur = 0.0;
    CHECK(meter_cost_eur(&meter, 999, &eur)); /* the time awake is not what it bills */
    /* (40×0.5 + 60×3 + (10+5)×2 + 30×12 − (10×0.5 + 60×3)×(1 − 0.05/0.5)) / 1e6 × 0.92 */
    CHECK_NEAR(eur, 423.5 / 1000000.0 * 0.92, 1e-9);
    /* Reports add up. */
    meter_add(&meter, &REPORT);
    CHECK(meter_cost_eur(&meter, 0, &eur));
    CHECK_NEAR(eur, 2 * 423.5 / 1000000.0 * 0.92, 1e-9);
}

static void a_figure_that_would_be_partial_is_none(void)
{
    /* Audio was counted and the tariff says nothing of it: no figure, never one pricing it as
     * text. */
    lia_rates_t text_only = TOKEN_RATES;
    text_only.has_audio_output = false;
    meter_start(&meter, &text_only, false, 0.0);
    meter_add(&meter, &REPORT);
    double eur = 0.0;
    CHECK(!meter_cost_eur(&meter, 0, &eur));
    CHECK(meter_line(&meter, 0, TEXTS_FR, line, sizeof(line)) == 0 && line[0] == '\0');
    /* A model the vendor bills itself: nothing counted on the device. */
    meter_start(&meter, NULL, true, 2.0);
    CHECK(!meter_cost_eur(&meter, 60, &eur) && !meter_reached(&meter, 3600));
    CHECK(meter_line(&meter, 60, TEXTS_FR, line, sizeof(line)) == 0);
}

static void a_duration_billed_model_tolls_with_the_time_awake(void)
{
    meter_start(&meter, &MINUTE_RATES, false, 0.0);
    double eur = 0.0;
    CHECK(meter_cost_eur(&meter, 90, &eur));
    CHECK_NEAR(eur, 0.02 * 1.5 * 0.92, 1e-8);
    lia_rates_t hourly = MINUTE_RATES;
    hourly.unit = LIA_PRICE_PER_AUDIO_HOUR;
    hourly.input = 0.6;
    meter_start(&meter, &hourly, false, 0.0);
    CHECK(meter_cost_eur(&meter, 1800, &eur));
    CHECK_NEAR(eur, 0.3 * 0.92, 1e-8);
    /* A cached rate at or above the input's is no discount: full rate, never under. */
    lia_rates_t odd = TOKEN_RATES;
    odd.cached_input = 0.5;
    meter_start(&meter, &odd, false, 0.0);
    meter_add(&meter, &REPORT);
    CHECK(meter_cost_eur(&meter, 0, &eur));
    CHECK_NEAR(eur, 590.0 / 1000000.0 * 0.92, 1e-9);
}

static void the_ceiling_is_reached_when_the_cost_meets_it(void)
{
    /* 0.02 $ a minute at 0.92: 0.02 € is reached past 65.2 s. */
    meter_start(&meter, &MINUTE_RATES, true, 0.02);
    CHECK(!meter_reached(&meter, 65));
    CHECK(meter_reached(&meter, 66));
    /* No ceiling set: never reached. */
    meter_start(&meter, &MINUTE_RATES, false, 0.0);
    CHECK(!meter_reached(&meter, 1000000));
}

static void the_line_beside_the_clock_speaks_the_persons_language(void)
{
    meter_start(&meter, &MINUTE_RATES, true, 2.0);
    CHECK(meter_line(&meter, 90, TEXTS_FR, line, sizeof(line)) > 0);
    CHECK(strcmp(line, "0,0276 \xE2\x82\xAC / 2,00 \xE2\x82\xAC") == 0);
    meter_line(&meter, 90, TEXTS_EN, line, sizeof(line));
    CHECK(strcmp(line, "\xE2\x82\xAC" "0.0276 / \xE2\x82\xAC" "2.00") == 0);
    /* Without a ceiling, the cost alone; an amount rounds to its last figure. */
    meter_start(&meter, &MINUTE_RATES, false, 0.0);
    meter_line(&meter, 0, TEXTS_DE, line, sizeof(line));
    CHECK(strcmp(line, "0,0000 \xE2\x82\xAC") == 0);
    char amount[32];
    CHECK(meter_money(1.99999, 2, TEXT_MONEY_EUR, TEXTS_IT, amount, sizeof(amount)) > 0);
    CHECK(strcmp(amount, "2,00 \xE2\x82\xAC") == 0);
    meter_money(12.345, 4, TEXT_MONEY_EUR, TEXTS_ZH, amount, sizeof(amount));
    CHECK(strcmp(amount, "\xE2\x82\xAC" "12.3450") == 0);
}

static void the_vendors_bill_is_said_in_its_own_unit(void)
{
    lia_vendor_bill_t bill = {.has_cost_usd = true, .cost_usd = 0.12, .has_credits = true,
                              .credits = 840};
    CHECK(meter_bill_line(&bill, TEXTS_FR, line, sizeof(line)) > 0);
    CHECK(strcmp(line, "Co\xC3\xBBt : 0,12 $") == 0);
    meter_bill_line(&bill, TEXTS_EN, line, sizeof(line));
    CHECK(strcmp(line, "Cost: $0.12") == 0);
    bill.has_cost_usd = false;
    meter_bill_line(&bill, TEXTS_FR, line, sizeof(line));
    CHECK(strcmp(line, "Co\xC3\xBBt : 840 cr\xC3\xA9" "dits") == 0);
    bill.has_credits = false;
    CHECK(meter_bill_line(&bill, TEXTS_FR, line, sizeof(line)) == 0 && line[0] == '\0');
    CHECK(meter_bill_line(NULL, TEXTS_FR, line, sizeof(line)) == 0);
}

int main(void)
{
    RUN(a_token_billed_model_is_priced_from_the_reports);
    RUN(a_figure_that_would_be_partial_is_none);
    RUN(a_duration_billed_model_tolls_with_the_time_awake);
    RUN(the_ceiling_is_reached_when_the_cost_meets_it);
    RUN(the_line_beside_the_clock_speaks_the_persons_language);
    RUN(the_vendors_bill_is_said_in_its_own_unit);
    return test_summary("meter");
}
