/* Minimal host test harness: checks are counted, a failure names its file and line. */
#pragma once

#include <math.h>
#include <stdio.h>

static int test_checks;
static int test_failures;

#define CHECK(condition)                                                              \
    do {                                                                              \
        test_checks++;                                                                \
        if (!(condition)) {                                                           \
            test_failures++;                                                          \
            printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);             \
        }                                                                             \
    } while (0)

#define CHECK_NEAR(actual, expected, tolerance)                                       \
    do {                                                                              \
        const float check_actual = (float)(actual);                                   \
        const float check_expected = (float)(expected);                               \
        test_checks++;                                                                \
        if (!(fabsf(check_actual - check_expected) <= (float)(tolerance))) {          \
            test_failures++;                                                          \
            printf("  FAIL %s:%d: %s = %g, expected %g (+/- %g)\n", __FILE__, __LINE__, \
                   #actual, (double)check_actual, (double)check_expected,             \
                   (double)(float)(tolerance));                                       \
        }                                                                             \
    } while (0)

/* Each result is written out at once: a test that crashes later cannot take it with it. */
#define RUN(test)                                                                     \
    do {                                                                              \
        const int failures_before = test_failures;                                    \
        test();                                                                       \
        printf("%s %s\n", test_failures == failures_before ? "ok  " : "FAIL", #test); \
        fflush(stdout);                                                               \
    } while (0)

static inline int test_summary(const char *name)
{
    printf("%s: %d checks, %d failures\n", name, test_checks, test_failures);
    return test_failures == 0 ? 0 : 1;
}
