/* net - a burst of echoes over a raw socket (see link_echo.h). */
#include "link_echo.h"

#include <stdint.h>
#include <sys/time.h>
#include <unistd.h>

#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "lwip/sockets.h"

/** Whose echoes they are, among those of the device's other programs. */
#define ECHO_ID 0x4C49u
/** The longest an answer is waited for before the burst's clock is read again. */
#define ANSWER_WAIT_MS 10
/** An answer's two headers, the first with all the options it may have: the rest is not kept. */
#define HEADERS_MAX_BYTES (60 + LINK_ECHO_HEADER_BYTES)

/* The numbers go on from one burst to the next: a late answer is never taken for a new one's. */
static uint16_t s_next_number;

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

/* A raw socket that only hears the gateway, and never waits long for it; -1: none. */
static int open_to_gateway(void)
{
    esp_netif_ip_info_t ip;
    if (esp_netif_get_ip_info(esp_netif_get_default_netif(), &ip) != ESP_OK || ip.gw.addr == 0) {
        return -1;
    }
    const struct sockaddr_in gateway = {.sin_family = AF_INET, .sin_addr.s_addr = ip.gw.addr};
    const struct timeval wait = {.tv_usec = ANSWER_WAIT_MS * 1000};
    const int fd = socket(AF_INET, SOCK_RAW, IPPROTO_ICMP);
    if (fd >= 0 && (connect(fd, (const struct sockaddr *)&gateway, sizeof(gateway)) != 0 ||
                    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &wait, sizeof(wait)) != 0)) {
        close(fd);
        return -1;
    }
    return fd;
}

static bool play(link_burst_t *burst, int fd, uint8_t echo[LINK_ECHO_BYTES], bool (*go_on)(void))
{
    link_burst_start(burst, s_next_number, now_ms());
    while (!link_burst_over(burst, now_ms())) {
        if (!go_on()) {
            return false;
        }
        uint16_t number;
        while (link_burst_next(burst, now_ms(), &number)) {
            link_echo_write(echo, ECHO_ID, number);
            /* One the stack takes no more is one that never comes back: counted as such. */
            (void)send(fd, echo, LINK_ECHO_BYTES, 0);
        }
        uint8_t headers[HEADERS_MAX_BYTES];
        const ssize_t len = recv(fd, headers, sizeof(headers), 0);
        if (len > 0 && link_echo_read(headers, (size_t)len, ECHO_ID, &number)) {
            link_burst_answered(burst, number);
        }
    }
    s_next_number = burst->next;
    return true;
}

bool link_echo_burst(link_burst_t *burst, bool (*go_on)(void))
{
    uint8_t *echo = heap_caps_malloc(LINK_ECHO_BYTES, MALLOC_CAP_SPIRAM);
    const int fd = echo != NULL ? open_to_gateway() : -1;
    const bool whole = fd >= 0 && play(burst, fd, echo, go_on);
    if (fd >= 0) {
        close(fd);
    }
    heap_caps_free(echo);
    return whole;
}
