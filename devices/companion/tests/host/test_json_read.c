/* sources: components/json_lite/src */
/* Reading JSON without allocating: whole documents validated, members found, values bounded. */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "test.h"

static bool valid(const char *text)
{
    json_value_t doc;
    return json_read_document(text, strlen(text), &doc);
}

static json_value_t document(const char *text)
{
    json_value_t doc = {0};
    CHECK(json_read_document(text, strlen(text), &doc));
    return doc;
}

static void well_formed_documents_are_read(void)
{
    const char *texts[] = {
        "{}",
        " { \"a\" : 1 } ",
        "[]",
        "[1, -2, 0, 3.25, -0.5e-3, 1E10, 2e+2]",
        "\"just a string\"",
        "true",
        "false",
        "null",
        "{\"a\": {\"b\": [true, false, null, {\"c\": \"d\"}]}, \"e\": []}",
        "{\"s\": \"\\\" \\\\ \\/ \\b \\f \\n \\r \\t \\u00e9 \\ud83d\\ude00\"}",
        "\t\r\n{\"k\":\"caf\xc3\xa9\"}\n",
    };
    for (size_t i = 0; i < sizeof(texts) / sizeof(texts[0]); i++) {
        CHECK(valid(texts[i]));
    }
    json_value_t doc = document(" {\"a\": 1} ");
    CHECK(doc.kind == JSON_OBJECT);
    CHECK(doc.len == strlen("{\"a\": 1}"));
}

static void malformed_documents_are_refused(void)
{
    const char *texts[] = {
        "",
        "   ",
        "{",
        "}",
        "{\"a\":}",
        "{\"a\" 1}",
        "{\"a\":1,}",
        "[1,]",
        "[1 2]",
        "{a:1}",
        "{'a':1}",
        "01",
        "1.",
        ".5",
        "+1",
        "-",
        "1e",
        "NaN",
        "Infinity",
        "tru",
        "nul",
        "\"unterminated",
        "\"bad \\x escape\"",
        "\"short \\u12\"",
        "\"raw\tcontrol\"",
        "{} x",
        "1 2",
        "/* comment */ {}",
        "{\"a\":1}}",
        "[[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]]",
    };
    for (size_t i = 0; i < sizeof(texts) / sizeof(texts[0]); i++) {
        CHECK(!valid(texts[i]));
    }
    /* Sixteen levels are allowed, seventeen are not (the last text above). */
    CHECK(valid("[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]"));
}

static void only_the_given_length_is_read(void)
{
    const char *text = "{\"a\": 1}garbage";
    json_value_t doc;
    CHECK(json_read_document(text, strlen("{\"a\": 1}"), &doc));
    CHECK(!json_read_document(text, strlen(text), &doc));
    /* Cut inside the value: refused, never read past the end. */
    CHECK(!json_read_document(text, 5, &doc));
    CHECK(!json_read_document("\"abc\"", 4, &doc));
}

static void members_are_found_by_name(void)
{
    json_value_t doc = document(
        "{\"a\": 1, \"nested\": {\"b\": \"x\", \"list\": [1, {\"c\": 2}]}, \"a\": 2,"
        " \"\\u0061b\": 3}");
    json_value_t a = json_read_member(&doc, "a");
    int64_t number = 0;
    CHECK(a.kind == JSON_NUMBER && json_read_int(&a, 0, 9, &number) && number == 1);

    json_value_t nested = json_read_member(&doc, "nested");
    CHECK(nested.kind == JSON_OBJECT);
    json_value_t b = json_read_member(&nested, "b");
    CHECK(b.kind == JSON_STRING);
    CHECK(json_read_member(&nested, "list").kind == JSON_ARRAY);
    /* A member of the outer object is not one of the inner, nor the reverse. */
    CHECK(json_read_member(&nested, "a").kind == JSON_ABSENT);
    CHECK(json_read_member(&doc, "b").kind == JSON_ABSENT);
    CHECK(json_read_member(&doc, "c").kind == JSON_ABSENT);
    /* A name written with an escape is the same name. */
    json_value_t ab = json_read_member(&doc, "ab");
    CHECK(json_read_int(&ab, 0, 9, &number) && number == 3);
    /* Only an object has members. */
    CHECK(json_read_member(&b, "x").kind == JSON_ABSENT);
    json_value_t absent = {0};
    CHECK(json_read_member(&absent, "a").kind == JSON_ABSENT);
}

static void strings_are_unescaped_to_utf8(void)
{
    json_value_t doc = document("{\"plain\": \"hello\", \"escaped\": \"a\\\"b\\\\c\\/d\\ne\\tf\","
                                " \"latin\": \"caf\\u00e9\", \"raw\": \"caf\xc3\xa9\","
                                " \"emoji\": \"\\ud83d\\ude00\", \"empty\": \"\"}");
    char out[32];
    size_t length = 0;
    json_value_t value = json_read_member(&doc, "plain");
    CHECK(json_read_string(&value, out, sizeof(out), &length));
    CHECK(strcmp(out, "hello") == 0 && length == 5);
    value = json_read_member(&doc, "escaped");
    CHECK(json_read_string(&value, out, sizeof(out), NULL));
    CHECK(strcmp(out, "a\"b\\c/d\ne\tf") == 0);
    value = json_read_member(&doc, "latin");
    CHECK(json_read_string(&value, out, sizeof(out), &length));
    CHECK(strcmp(out, "caf\xc3\xa9") == 0 && length == 5);
    value = json_read_member(&doc, "raw");
    CHECK(json_read_string(&value, out, sizeof(out), NULL));
    CHECK(strcmp(out, "caf\xc3\xa9") == 0);
    value = json_read_member(&doc, "emoji");
    CHECK(json_read_string(&value, out, sizeof(out), &length));
    CHECK(strcmp(out, "\xf0\x9f\x98\x80") == 0 && length == 4);
    value = json_read_member(&doc, "empty");
    CHECK(json_read_string(&value, out, sizeof(out), &length));
    CHECK(out[0] == '\0' && length == 0);
}

static void a_string_that_does_not_fit_is_refused_whole(void)
{
    json_value_t doc = document("{\"s\": \"abcde\", \"u\": \"\\u00e9\\u00e9\"}");
    json_value_t s = json_read_member(&doc, "s");
    char out[8];
    memset(out, 'z', sizeof(out));
    CHECK(json_read_string(&s, out, 6, NULL));
    CHECK(strcmp(out, "abcde") == 0);
    CHECK(!json_read_string(&s, out, 5, NULL));
    CHECK(out[0] == '\0');
    /* Four bytes of UTF-8 do not fit in four bytes with the terminator. */
    json_value_t u = json_read_member(&doc, "u");
    CHECK(!json_read_string(&u, out, 4, NULL));
    CHECK(json_read_string(&u, out, 5, NULL));
    CHECK(!json_read_string(&s, out, 0, NULL));
    /* Measured without a buffer: what it would take, terminator aside. */
    size_t length = 0;
    CHECK(json_read_string_length(&s, &length) && length == 5);
    CHECK(json_read_string_length(&u, &length) && length == 4);
}

static void a_string_is_measured_or_refused(void)
{
    json_value_t doc = document("{\"emoji\": \"\\ud83d\\ude00!\", \"nul\": \"\\u0000\", \"n\": 1}");
    size_t length = 99;
    json_value_t value = json_read_member(&doc, "emoji");
    CHECK(json_read_string_length(&value, &length) && length == 5);
    value = json_read_member(&doc, "nul");
    CHECK(!json_read_string_length(&value, &length));
    value = json_read_member(&doc, "n");
    CHECK(!json_read_string_length(&value, &length));
}

static void strings_a_c_buffer_cannot_carry_are_refused(void)
{
    json_value_t doc = document("{\"nul\": \"a\\u0000b\", \"high\": \"\\ud83d\","
                                " \"low\": \"\\ude00x\","
                                " \"twice\": \"\\ud83d\\ud83d\", \"number\": 3}");
    char out[16];
    const char *names[] = {"nul", "high", "low", "twice", "number", "missing"};
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
        json_value_t value = json_read_member(&doc, names[i]);
        CHECK(!json_read_string(&value, out, sizeof(out), NULL));
    }
}

static void integers_are_read_within_their_bounds(void)
{
    json_value_t doc = document("{\"zero\": 0, \"neg\": -12, \"pos\": 300, \"frac\": 3.5,"
                                " \"exp\": 1e3, \"huge\": 99999999999999999999, \"text\": \"3\","
                                " \"max\": 9223372036854775807, \"min\": -9223372036854775808}");
    int64_t out = 0;
    json_value_t value = json_read_member(&doc, "zero");
    CHECK(json_read_int(&value, 0, 0, &out) && out == 0);
    value = json_read_member(&doc, "neg");
    CHECK(json_read_int(&value, -12, 0, &out) && out == -12);
    CHECK(!json_read_int(&value, -11, 0, &out));
    value = json_read_member(&doc, "pos");
    CHECK(json_read_int(&value, 0, 300, &out) && out == 300);
    CHECK(!json_read_int(&value, 0, 299, &out));
    value = json_read_member(&doc, "max");
    CHECK(json_read_int(&value, INT64_MIN, INT64_MAX, &out) && out == INT64_MAX);
    value = json_read_member(&doc, "min");
    CHECK(json_read_int(&value, INT64_MIN, INT64_MAX, &out) && out == INT64_MIN);
    const char *refused[] = {"frac", "exp", "huge", "text", "missing"};
    for (size_t i = 0; i < sizeof(refused) / sizeof(refused[0]); i++) {
        value = json_read_member(&doc, refused[i]);
        CHECK(!json_read_int(&value, INT64_MIN, INT64_MAX, &out));
    }
}

static void numbers_are_read_within_their_bounds(void)
{
    json_value_t doc = document("{\"rate\": 0.92, \"int\": 12, \"neg\": -2.5E+2, \"small\": 1e-3,"
                                " \"huge\": 1e400, \"text\": \"0.5\", \"nothing\": null,"
                                " \"long\": 0.1000000000000000000000000000000000000000000000000000"
                                "00000000001}");
    /* The constants below are single precision (-fsingle-precision-constant, as on the device):
     * the tolerances are a float's, the value read a double's. */
    double out = 0.0;
    json_value_t value = json_read_member(&doc, "rate");
    CHECK(json_read_number(&value, 0.0, 1.0, &out));
    CHECK_NEAR(out, 0.92, 1e-6);
    value = json_read_member(&doc, "int");
    CHECK(json_read_number(&value, 0.0, 100.0, &out));
    CHECK(out == 12);
    value = json_read_member(&doc, "neg");
    CHECK(json_read_number(&value, -1000.0, 0.0, &out));
    CHECK(out == -250);
    CHECK(!json_read_number(&value, 0.0, 1000.0, &out)); /* out of its bounds */
    value = json_read_member(&doc, "small");
    CHECK(json_read_number(&value, 0.0, 1.0, &out));
    CHECK_NEAR(out, 0.001, 1e-9);
    /* Not a finite number of a numeral the device keeps: refused, never rounded to one. */
    const char *refused[] = {"huge", "text", "nothing", "long", "missing"};
    for (size_t i = 0; i < sizeof(refused) / sizeof(refused[0]); i++) {
        value = json_read_member(&doc, refused[i]);
        CHECK(!json_read_number(&value, -1e30, 1e30, &out));
    }
    /* An infinity is no figure, even within bounds that would take any. */
    value = json_read_member(&doc, "huge");
    CHECK(!json_read_number(&value, -HUGE_VAL, HUGE_VAL, &out));
}

static void elements_are_found_by_their_place(void)
{
    json_value_t doc = document("{\"list\": [ 1, \"a\" , {\"b\": [2]}, [3, 4] ], \"none\": [],"
                                " \"word\": \"x\"}");
    json_value_t list = json_read_member(&doc, "list");
    int64_t number = 0;
    json_value_t element = json_read_element(&list, 0);
    CHECK(json_read_int(&element, 0, 10, &number) && number == 1);
    element = json_read_element(&list, 1);
    char text[8];
    CHECK(json_read_string(&element, text, sizeof(text), NULL) && strcmp(text, "a") == 0);
    element = json_read_element(&list, 2);
    json_value_t inner = json_read_member(&element, "b");
    json_value_t two = json_read_element(&inner, 0);
    CHECK(json_read_int(&two, 0, 10, &number) && number == 2);
    element = json_read_element(&list, 3);
    CHECK(element.kind == JSON_ARRAY);
    CHECK(json_read_element(&list, 4).kind == JSON_ABSENT);
    json_value_t none = json_read_member(&doc, "none");
    CHECK(json_read_element(&none, 0).kind == JSON_ABSENT);
    json_value_t word = json_read_member(&doc, "word");
    CHECK(json_read_element(&word, 0).kind == JSON_ABSENT);
    CHECK(json_read_element(NULL, 0).kind == JSON_ABSENT);
}

static void booleans_are_read(void)
{
    json_value_t doc = document("{\"yes\": true, \"no\": false, \"nothing\": null, \"one\": 1}");
    bool out = false;
    json_value_t value = json_read_member(&doc, "yes");
    CHECK(json_read_bool(&value, &out) && out);
    value = json_read_member(&doc, "no");
    CHECK(json_read_bool(&value, &out) && !out);
    value = json_read_member(&doc, "nothing");
    CHECK(value.kind == JSON_NULL && !json_read_bool(&value, &out));
    value = json_read_member(&doc, "one");
    CHECK(!json_read_bool(&value, &out));
}

int main(void)
{
    RUN(well_formed_documents_are_read);
    RUN(malformed_documents_are_refused);
    RUN(only_the_given_length_is_read);
    RUN(members_are_found_by_name);
    RUN(strings_are_unescaped_to_utf8);
    RUN(a_string_that_does_not_fit_is_refused_whole);
    RUN(a_string_is_measured_or_refused);
    RUN(strings_a_c_buffer_cannot_carry_are_refused);
    RUN(integers_are_read_within_their_bounds);
    RUN(numbers_are_read_within_their_bounds);
    RUN(elements_are_found_by_their_place);
    RUN(booleans_are_read);
    return test_summary("json_read");
}
