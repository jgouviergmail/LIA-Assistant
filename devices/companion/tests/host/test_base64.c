/* sources: components/voice_link/src components/json_lite/src */
/* Base64 for the voice's frames: RFC 4648 both ways, as a JSON string may carry it. */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "test.h"
#include "voice_link/base64.h"

static char text[1024];
static uint8_t bytes[1024];

static void the_rfc_vectors_encode_and_decode(void)
{
    const char *plain[] = {"", "f", "fo", "foo", "foob", "fooba", "foobar"};
    const char *coded[] = {"", "Zg==", "Zm8=", "Zm9v", "Zm9vYg==", "Zm9vYmE=", "Zm9vYmFy"};
    for (size_t i = 0; i < sizeof(plain) / sizeof(plain[0]); i++) {
        size_t written = 0;
        CHECK(base64_encode((const uint8_t *)plain[i], strlen(plain[i]), text, sizeof(text),
                            &written));
        CHECK(strcmp(text, coded[i]) == 0 && written == strlen(coded[i]));
        CHECK(base64_encoded_length(strlen(plain[i])) == strlen(coded[i]));
        CHECK(base64_decode(coded[i], strlen(coded[i]), bytes, sizeof(bytes), &written));
        CHECK(written == strlen(plain[i]) && memcmp(bytes, plain[i], written) == 0);
        CHECK(base64_decoded_max(strlen(coded[i])) >= written);
    }
}

static void every_byte_goes_there_and_back(void)
{
    uint8_t all[256];
    for (int i = 0; i < 256; i++) {
        all[i] = (uint8_t)i;
    }
    size_t coded = 0;
    CHECK(base64_encode(all, sizeof(all), text, sizeof(text), &coded));
    size_t decoded = 0;
    CHECK(base64_decode(text, coded, bytes, sizeof(bytes), &decoded));
    CHECK(decoded == sizeof(all) && memcmp(bytes, all, sizeof(all)) == 0);
}

static void a_json_string_may_escape_its_slashes_or_leave_out_its_padding(void)
{
    size_t written = 0;
    /* "/w==" is 0xFF: a JSON writer may send it as "\/w==". */
    CHECK(base64_decode("\\/w==", 5, bytes, sizeof(bytes), &written));
    CHECK(written == 1 && bytes[0] == 0xFF);
    CHECK(base64_decode("Zm9vYg", 6, bytes, sizeof(bytes), &written));
    CHECK(written == 4 && memcmp(bytes, "foob", 4) == 0);
    CHECK(base64_decode("Zm9vYmE", 7, bytes, sizeof(bytes), &written));
    CHECK(written == 5 && memcmp(bytes, "fooba", 5) == 0);
}

static void what_is_not_base64_is_refused(void)
{
    size_t written = 0;
    const char *wrong[] = {"Zm9v!", "Zm 9v", "Zm9v\\n", "Zm9\\v", "Z",
                           "Zm9vY", "Zg=a",  "Zg===",   "=Zg="};
    for (size_t i = 0; i < sizeof(wrong) / sizeof(wrong[0]); i++) {
        CHECK(!base64_decode(wrong[i], strlen(wrong[i]), bytes, sizeof(bytes), &written));
    }
}

static void what_does_not_fit_is_refused_never_cut(void)
{
    size_t written = 0;
    CHECK(!base64_encode((const uint8_t *)"foobar", 6, text, 8, &written)); /* 8 + terminator */
    CHECK(base64_encode((const uint8_t *)"foobar", 6, text, 9, &written) && written == 8);
    CHECK(!base64_decode("Zm9vYmFy", 8, bytes, 5, &written));
    CHECK(base64_decode("Zm9vYmFy", 8, bytes, 6, &written) && written == 6);
}

int main(void)
{
    RUN(the_rfc_vectors_encode_and_decode);
    RUN(every_byte_goes_there_and_back);
    RUN(a_json_string_may_escape_its_slashes_or_leave_out_its_padding);
    RUN(what_is_not_base64_is_refused);
    RUN(what_does_not_fit_is_refused_never_cut);
    return test_summary("base64");
}
