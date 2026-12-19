/* sources: components/json_lite/src */
/* Writing what the device sends: strings escaped, UTF-8 made valid, cut whole characters. */
#include <stdbool.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "json_lite/json_write.h"
#include "test.h"

/* `text` written as one JSON string of at most `chars` characters. */
static bool string_of(const char *text, size_t chars, char *out, size_t max)
{
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_string(&w, text, chars);
    return json_write_end(&w);
}

static void strings_are_escaped(void)
{
    char out[64];
    CHECK(string_of("plain", 0, out, sizeof(out)));
    CHECK(strcmp(out, "\"plain\"") == 0);
    CHECK(string_of("a\"b\\c/d", 0, out, sizeof(out)));
    CHECK(strcmp(out, "\"a\\\"b\\\\c/d\"") == 0);
    CHECK(string_of("\b\f\n\r\t\x01\x1f", 0, out, sizeof(out)));
    CHECK(strcmp(out, "\"\\b\\f\\n\\r\\t\\u0001\\u001f\"") == 0);
    CHECK(string_of("", 0, out, sizeof(out)));
    CHECK(strcmp(out, "\"\"") == 0);
    CHECK(string_of(NULL, 0, out, sizeof(out)));
    CHECK(strcmp(out, "null") == 0);
}

static void valid_utf8_passes_and_broken_utf8_is_replaced(void)
{
    char out[64];
    CHECK(string_of("caf\xc3\xa9 \xe2\x80\x99 \xf0\x9f\x98\x80", 0, out, sizeof(out)));
    CHECK(strcmp(out, "\"caf\xc3\xa9 \xe2\x80\x99 \xf0\x9f\x98\x80\"") == 0);
    /* A lone continuation byte, a cut sequence, an overlong form, a surrogate, past U+10FFFF. */
    const char *broken[] = {
        "\x80", "\xc3", "\xe2\x80", "\xc0\xaf", "\xed\xa0\x80", "\xf4\x90\x80\x80",
    };
    for (size_t i = 0; i < sizeof(broken) / sizeof(broken[0]); i++) {
        CHECK(string_of(broken[i], 0, out, sizeof(out)));
        json_value_t doc;
        CHECK(json_read_document(out, strlen(out), &doc));
        CHECK(strstr(out, "\xef\xbf\xbd") != NULL);
        /* Every byte of the broken input became a replacement character, nothing else. */
        size_t replacements = 0;
        for (const char *p = out; (p = strstr(p, "\xef\xbf\xbd")) != NULL; p += 3) {
            replacements++;
        }
        CHECK(replacements == strlen(broken[i]));
        CHECK(strlen(out) == 2 + 3 * strlen(broken[i]));
    }
}

static void a_string_is_cut_at_whole_characters(void)
{
    char out[64];
    CHECK(string_of("abcdef", 3, out, sizeof(out)));
    CHECK(strcmp(out, "\"abc\"") == 0);
    CHECK(string_of("\xc3\xa9\xc3\xa9\xc3\xa9", 2, out, sizeof(out)));
    CHECK(strcmp(out, "\"\xc3\xa9\xc3\xa9\"") == 0);
    CHECK(string_of("\xf0\x9f\x98\x80x", 1, out, sizeof(out)));
    CHECK(strcmp(out, "\"\xf0\x9f\x98\x80\"") == 0);
    /* Escapes count as the one character they write. */
    CHECK(string_of("\"\"\"", 2, out, sizeof(out)));
    CHECK(strcmp(out, "\"\\\"\\\"\"") == 0);
    CHECK(string_of("ab", 5, out, sizeof(out)));
    CHECK(strcmp(out, "\"ab\"") == 0);
}

static void a_body_that_does_not_fit_is_refused_whole(void)
{
    char out[8];
    memset(out, 'z', sizeof(out));
    json_writer_t w;
    json_write_begin(&w, out, sizeof(out));
    json_write_raw(&w, "{\"a\":");
    json_write_string(&w, "long", 0);
    json_write_raw(&w, "}");
    CHECK(!json_write_end(&w));
    CHECK(out[0] == '\0');
    /* Exactly the room it needs: written, terminated. */
    char exact[7];
    json_write_begin(&w, exact, sizeof(exact));
    json_write_raw(&w, "{");
    json_write_string(&w, "ab", 0);
    json_write_raw(&w, "}");
    CHECK(json_write_end(&w));
    CHECK(strcmp(exact, "{\"ab\"}") == 0);
    /* No room at all. */
    json_write_begin(&w, exact, 0);
    json_write_raw(&w, "x");
    CHECK(!json_write_end(&w));
    /* A write that fills the buffer leaves no room for the terminator: refused, and nothing is
     * written past the buffer (the guard byte stays). */
    struct {
        char out[4];
        char guard;
    } bounded = {.guard = 'G'};
    json_write_begin(&w, bounded.out, sizeof(bounded.out));
    json_write_raw(&w, "abcd");
    CHECK(!json_write_end(&w));
    CHECK(bounded.out[0] == '\0' && bounded.guard == 'G');
    json_write_begin(&w, bounded.out, sizeof(bounded.out));
    json_write_raw(&w, "abc");
    CHECK(json_write_end(&w) && strcmp(bounded.out, "abc") == 0 && bounded.guard == 'G');
}

static void what_is_written_reads_back(void)
{
    char out[256];
    json_writer_t w;
    json_write_begin(&w, out, sizeof(out));
    json_write_raw(&w, "{\"user_text\":");
    json_write_string(&w, "Qu'ai-je demain ?\n\"Rien\"", 0);
    json_write_raw(&w, ",\"assistant_text\":");
    json_write_string(&w, NULL, 0);
    json_write_raw(&w, "}");
    CHECK(json_write_end(&w));
    json_value_t doc;
    CHECK(json_read_document(out, strlen(out), &doc));
    char text[64];
    json_value_t user = json_read_member(&doc, "user_text");
    CHECK(json_read_string(&user, text, sizeof(text), NULL));
    CHECK(strcmp(text, "Qu'ai-je demain ?\n\"Rien\"") == 0);
    CHECK(json_read_member(&doc, "assistant_text").kind == JSON_NULL);
}

int main(void)
{
    RUN(strings_are_escaped);
    RUN(valid_utf8_passes_and_broken_utf8_is_replaced);
    RUN(a_string_is_cut_at_whole_characters);
    RUN(a_body_that_does_not_fit_is_refused_whole);
    RUN(what_is_written_reads_back);
    return test_summary("json_write");
}
