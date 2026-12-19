/*
 * companion_app - the person's meter on the device (design 2026-12-17; ADR-300 wave 3 as the page
 * keeps it, apps/web/src/lib/live/meter.ts): what a session costs THEM, on their own key,
 * counted from the provider's usage reports and the tariff LIA published at the opening; a
 * duration-billed model tolls with the time awake. Indicative, shown beside the clock, recorded
 * nowhere; a ceiling the person set ends the session when the cost meets it.
 *
 * The cost is a claim: computed only when every rate the usage needs is declared, never a partial
 * figure that would under-report. A model the vendor bills itself has no live figure: its bill
 * comes with the end (meter_bill_line). Portable C.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "lia_client/door.h"
#include "texts/texts.h"
#include "voice_link/voice_usage.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool priced; /**< The model's tariff is known: a cost can be counted. */
    lia_rates_t rates;
    bool has_budget;
    double budget_eur;
    voice_usage_t tokens; /**< The provider's reports, added. */
} meter_t;

/** @brief A new session: its tariff (NULL: billed by the vendor) and the person's ceiling. */
void meter_start(meter_t *m, const lia_rates_t *rates, bool has_budget, double budget_eur);

/** @brief One usage report of the provider, added. */
void meter_add(meter_t *m, const voice_usage_t *usage);

/** @brief The cost so far in euros after `awake_s` seconds awake; false when none can be
 *  counted (no tariff, or a rate the usage needs is not declared). */
bool meter_cost_eur(const meter_t *m, uint32_t awake_s, double *eur);

/** @brief Whether the cost meets the ceiling the person set. */
bool meter_reached(const meter_t *m, uint32_t awake_s);

/** @brief « 0,0450 € », or « 0,0450 € / 2,00 € » beside the ceiling, in `language`; "" when no
 *  cost can be counted. @return The length written. */
size_t meter_line(const meter_t *m, uint32_t awake_s, texts_language_t language, char *out,
                  size_t size);

/** @brief An amount with `decimals` figures after the language's separator, in `pattern`'s
 *  currency (TEXT_MONEY_EUR, TEXT_MONEY_USD). @return The length written. */
size_t meter_money(double amount, int decimals, text_id_t pattern, texts_language_t language,
                   char *out, size_t size);

/** @brief The vendor's own bill, said once at the end: its cost in dollars, else its credits;
 *  "" when it states neither. @return The length written. */
size_t meter_bill_line(const lia_vendor_bill_t *bill, texts_language_t language, char *out,
                       size_t size);

#ifdef __cplusplus
}
#endif
