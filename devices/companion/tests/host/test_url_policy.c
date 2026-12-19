/* sources: components/net/src */
/* Which addresses of LIA may be used: TLS always, plain HTTP to the local network if allowed. */
#include <stdbool.h>
#include <string.h>

#include "net/url_policy.h"
#include "test.h"

static url_verdict_t check(const char *url, bool allow_plain)
{
    url_parts_t parts;
    return url_policy_check(url, allow_plain, &parts);
}

static void tls_is_always_accepted(void)
{
    url_parts_t parts;
    CHECK(url_policy_check("https://lia.example.org/api/v1", false, &parts) == URL_ACCEPTED);
    CHECK(parts.tls && parts.port == 443 && strcmp(parts.host, "lia.example.org") == 0);
    CHECK(url_policy_check("HTTPS://LIA.Example.org:8443", false, &parts) == URL_ACCEPTED);
    CHECK(parts.port == 8443 && strcmp(parts.host, "lia.example.org") == 0);
    CHECK(check("https://192.168.1.20", false) == URL_ACCEPTED);
}

static void plain_http_needs_the_setting_and_a_local_host(void)
{
    url_parts_t parts;
    CHECK(check("http://192.168.1.20:8000/api/v1", false) == URL_PLAIN_REFUSED);
    CHECK(url_policy_check("http://192.168.1.20:8000/api/v1", true, &parts) == URL_ACCEPTED);
    CHECK(!parts.tls && parts.port == 8000);
    CHECK(url_policy_check("http://nas.local/api/v1", true, &parts) == URL_ACCEPTED);
    CHECK(parts.port == 80);
    CHECK(check("http://lia.example.org/api/v1", true) == URL_PLAIN_NOT_LOCAL);
    CHECK(check("http://8.8.8.8", true) == URL_PLAIN_NOT_LOCAL);
}

static void the_local_network_is_its_private_addresses_and_names(void)
{
    const char *local[] = {"10.0.0.1",   "10.255.255.255", "172.16.0.1",   "172.31.255.254",
                           "192.168.0.1", "169.254.10.20", "127.0.0.1",    "nas",
                           "nas.local",   "box.lan",       "pi.home.arpa", "srv.internal",
                           "NAS.LOCAL"};
    const char *remote[] = {"172.15.255.255", "172.32.0.1",   "192.169.0.1",   "11.0.0.1",
                            "8.8.8.8",        "lia.example.org", "local.example.org",
                            "example.local.org", "256.1.1.1", "10.0.0",        "10.0.0.1.2",
                            "", "1.2.3.4a"};
    int wrong = 0;
    for (size_t i = 0; i < sizeof(local) / sizeof(local[0]); i++) {
        if (!url_host_is_local(local[i])) {
            printf("     %s should be local\n", local[i]);
            wrong++;
        }
    }
    for (size_t i = 0; i < sizeof(remote) / sizeof(remote[0]); i++) {
        if (url_host_is_local(remote[i])) {
            printf("     %s should not be local\n", remote[i]);
            wrong++;
        }
    }
    CHECK(wrong == 0);
}

static void a_malformed_or_risky_address_is_refused(void)
{
    CHECK(check("lia.example.org", true) == URL_MALFORMED);
    CHECK(check("https://", true) == URL_MALFORMED);
    CHECK(check("https://:443/api", true) == URL_MALFORMED);
    CHECK(check("https://host:99999", true) == URL_MALFORMED);
    CHECK(check("https://host:", true) == URL_MALFORMED);
    CHECK(check("https://host:12ab", true) == URL_MALFORMED);
    CHECK(check("https://ho st", true) == URL_MALFORMED);
    CHECK(check("https://lia.example.org/api v1", true) == URL_MALFORMED);
    CHECK(check("https://lia.example.org/api\tv1", true) == URL_MALFORMED);
    CHECK(check("", true) == URL_MALFORMED);
    CHECK(check(NULL, true) == URL_MALFORMED);
    CHECK(check("ftp://lia.example.org", true) == URL_SCHEME_REFUSED);
    CHECK(check("https://user:secret@lia.example.org", true) == URL_CREDENTIALS);
    CHECK(check("http://user@192.168.1.2", true) == URL_CREDENTIALS);
    /* A host too long for its buffer is refused, not cut. */
    char long_host[120] = "https://";
    for (int i = 0; i < 100; i++) {
        strcat(long_host, "a");
    }
    CHECK(check(long_host, true) == URL_MALFORMED);
    CHECK(strcmp(url_verdict_name(URL_PLAIN_NOT_LOCAL), "plain_not_local") == 0);
}

int main(void)
{
    RUN(tls_is_always_accepted);
    RUN(plain_http_needs_the_setting_and_a_local_host);
    RUN(the_local_network_is_its_private_addresses_and_names);
    RUN(a_malformed_or_risky_address_is_refused);
    return test_summary("test_url_policy");
}
