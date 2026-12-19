/* companion_app - the person's meter on the device (see meter.h). */
#include "companion_app/meter.h"

#include <limits.h>
#include <math.h>
#include <string.h>

#define MILLION 1000000
#define SECONDS_PER_MINUTE 60
#define SECONDS_PER_HOUR 3600
/** The figures after the separator: a session's cost, its ceiling, a vendor's bill. */
#define COST_DECIMALS 4
#define CEILING_DECIMALS 2
#define BILL_DECIMALS 2
#define DECIMALS_MAX 6
#define AMOUNT_TEXT_MAX 32

void meter_start(meter_t *m, const lia_rates_t *rates, bool has_budget, double budget_eur)
{
    memset(m, 0, sizeof(*m));
    m->priced = rates != NULL;
    if (rates != NULL) {
        m->rates = *rates;
    }
    m->has_budget = has_budget && budget_eur > 0;
    m->budget_eur = budget_eur;
}

void meter_add(meter_t *m, const voice_usage_t *usage)
{
    m->tokens.text_in += usage->text_in;
    m->tokens.audio_in += usage->audio_in;
    m->tokens.cached_text_in += usage->cached_text_in;
    m->tokens.cached_audio_in += usage->cached_audio_in;
    m->tokens.text_out += usage->text_out;
    m->tokens.audio_out += usage->audio_out;
    m->tokens.thoughts += usage->thoughts;
}

/* What a cached input token costs, as a share of its modality's rate: 1 when the tariff states no
 * discount (a full-rate over-report, never an under-report). */
static double cache_ratio(const lia_rates_t *r)
{
    if (!r->has_cached_input || r->input <= 0 || r->cached_input >= r->input) {
        return 1;
    }
    return r->cached_input / r->input;
}

bool meter_cost_eur(const meter_t *m, uint32_t awake_s, double *eur)
{
    if (!m->priced) {
        return false;
    }
    const lia_rates_t *r = &m->rates;
    double usd = 0;
    if (r->unit == LIA_PRICE_PER_1M_TOKENS) {
        const voice_usage_t *t = &m->tokens;
        if ((t->audio_in > 0 || t->audio_out > 0) &&
            (!r->has_audio_input || !r->has_audio_output)) {
            return false; /* audio counted, and the tariff says nothing of it */
        }
        const double audio_in = r->has_audio_input ? r->audio_input : 0;
        const double audio_out = r->has_audio_output ? r->audio_output : 0;
        const double cached = (double)t->cached_text_in * r->input +
                              (double)t->cached_audio_in * audio_in;
        usd = ((double)t->text_in * r->input + (double)t->audio_in * audio_in +
               (double)(t->text_out + t->thoughts) * r->output + (double)t->audio_out * audio_out -
               cached * (1 - cache_ratio(r))) /
              MILLION;
    } else {
        const uint32_t per = r->unit == LIA_PRICE_PER_AUDIO_MINUTE ? SECONDS_PER_MINUTE
                                                                   : SECONDS_PER_HOUR;
        usd = (double)awake_s * r->input / per;
    }
    *eur = usd * r->usd_eur;
    return true;
}

bool meter_reached(const meter_t *m, uint32_t awake_s)
{
    double eur = 0;
    return m->has_budget && meter_cost_eur(m, awake_s, &eur) && eur >= m->budget_eur;
}

/* `amount` (0 at least) with `decimals` figures after `separator`, written by hand: the newlib
 * the device links may print no floating point. */
static void decimal(double amount, int decimals, const char *separator, char *out, size_t size)
{
    long long scale = 1;
    for (int i = 0; i < decimals; i++) {
        scale *= 10;
    }
    amount = amount > 0 ? amount : 0;
    const long long cap = LLONG_MAX / 10;
    const long long units = amount * (double)scale < (double)cap ? llround(amount * (double)scale)
                                                                 : cap;
    char digits[AMOUNT_TEXT_MAX];
    size_t first = sizeof(digits);
    digits[--first] = '\0';
    long long fraction = units % scale;
    for (int i = 0; i < decimals; i++) {
        digits[--first] = (char)('0' + (int)(fraction % 10));
        fraction /= 10;
    }
    const size_t separator_len = decimals > 0 ? strlen(separator) : 0;
    if (separator_len >= first) {
        out[0] = '\0';
        return;
    }
    first -= separator_len;
    memcpy(digits + first, separator, separator_len);
    long long whole = units / scale;
    do {
        digits[--first] = (char)('0' + (int)(whole % 10));
        whole /= 10;
    } while (whole > 0 && first > 0);
    const size_t length = sizeof(digits) - 1 - first;
    const size_t kept = length < size - 1 ? length : size - 1;
    memcpy(out, digits + first, kept);
    out[kept] = '\0';
}

size_t meter_money(double amount, int decimals, text_id_t pattern, texts_language_t language,
                   char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    decimals = decimals < 0 ? 0 : decimals > DECIMALS_MAX ? DECIMALS_MAX : decimals;
    char figures[AMOUNT_TEXT_MAX];
    decimal(amount, decimals, texts_get(TEXT_DECIMAL_SEPARATOR, language), figures,
            sizeof(figures));
    return texts_with_text(texts_get(pattern, language), figures, out, size);
}

size_t meter_line(const meter_t *m, uint32_t awake_s, texts_language_t language, char *out,
                  size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    out[0] = '\0';
    double eur = 0;
    if (!meter_cost_eur(m, awake_s, &eur)) {
        return 0;
    }
    size_t used = meter_money(eur, COST_DECIMALS, TEXT_MONEY_EUR, language, out, size);
    if (m->has_budget && used + 1 < size) {
        static const char BETWEEN[] = " / ";
        char ceiling[AMOUNT_TEXT_MAX];
        meter_money(m->budget_eur, CEILING_DECIMALS, TEXT_MONEY_EUR, language, ceiling,
                    sizeof(ceiling));
        if (used + strlen(BETWEEN) + strlen(ceiling) < size) {
            memcpy(out + used, BETWEEN, strlen(BETWEEN));
            used += strlen(BETWEEN);
            memcpy(out + used, ceiling, strlen(ceiling) + 1);
            used += strlen(ceiling);
        }
    }
    return used;
}

size_t meter_bill_line(const lia_vendor_bill_t *bill, texts_language_t language, char *out,
                       size_t size)
{
    if (out == NULL || size == 0) {
        return 0;
    }
    out[0] = '\0';
    char value[AMOUNT_TEXT_MAX * 2];
    if (bill != NULL && bill->has_cost_usd) {
        meter_money(bill->cost_usd, BILL_DECIMALS, TEXT_MONEY_USD, language, value, sizeof(value));
    } else if (bill != NULL && bill->has_credits) {
        const int credits = bill->credits < INT_MAX ? (int)bill->credits : INT_MAX;
        texts_with_number(texts_get(TEXT_CREDITS, language), credits, value, sizeof(value));
    } else {
        return 0;
    }
    return texts_with_text(texts_get(TEXT_NOTICE_VENDOR_BILL, language), value, out, size);
}
