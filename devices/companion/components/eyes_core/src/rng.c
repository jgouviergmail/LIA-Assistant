/* eyes_core - random numbers (xorshift32): small, fast, and the same on every machine. */
#include "eyes_internal.h"

uint32_t eyes_rng_seed(uint32_t seed)
{
    /* Spread the seed's bits (seeds are often small numbers), and never start from zero. */
    uint32_t x = seed + 0x9E3779B9u;
    x ^= x >> 16;
    x *= 0x85EBCA6Bu;
    x ^= x >> 13;
    x *= 0xC2B2AE35u;
    x ^= x >> 16;
    return x != 0u ? x : 0x9E3779B9u;
}

uint32_t eyes_rng_next(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

float eyes_rng_unit(uint32_t *state)
{
    /* 24 bits fit a float exactly: the result is below 1. */
    return (float)(eyes_rng_next(state) >> 8) * (1.0f / 16777216.0f);
}

float eyes_rng_range(uint32_t *state, float low, float high)
{
    return low + (high - low) * eyes_rng_unit(state);
}
