/* net - what the network in use carries (see link_probe.h). */
#include "net/link_probe.h"

#include <string.h>

/* The messages (RFC 792) and the header they come under (RFC 791). */
#define ECHO_REQUEST 8
#define ECHO_REPLY 0
#define IPV4_HEADER_MIN_BYTES 20u
#define IPV4_PROTOCOL_AT 9
#define PROTOCOL_ICMP 1

_Static_assert(IPV4_HEADER_MIN_BYTES + LINK_ECHO_BYTES <= 1500,
               "an echo goes whole in one frame of the network");
_Static_assert(LINK_ECHO_BYTES % 2 == 0, "its checksum is counted two bytes at a time");

static void put16(uint8_t *at, uint16_t value)
{
    at[0] = (uint8_t)(value >> 8);
    at[1] = (uint8_t)(value & 0xFFu);
}

static uint16_t get16(const uint8_t *at)
{
    return (uint16_t)(at[0] << 8 | at[1]);
}

/* The Internet checksum (RFC 1071). */
static uint16_t checksum(const uint8_t *bytes, size_t len)
{
    uint32_t sum = 0;
    for (size_t i = 0; i < len; i += 2) {
        sum += get16(bytes + i);
    }
    while (sum >> 16 != 0) {
        sum = (sum & 0xFFFFu) + (sum >> 16);
    }
    return (uint16_t)~sum;
}

void link_echo_write(uint8_t out[LINK_ECHO_BYTES], uint16_t id, uint16_t number)
{
    memset(out, 0, LINK_ECHO_BYTES);
    out[0] = ECHO_REQUEST;
    put16(out + 4, id);
    put16(out + 6, number);
    put16(out + 2, checksum(out, LINK_ECHO_BYTES));
}

bool link_echo_read(const uint8_t *packet, size_t len, uint16_t id, uint16_t *number)
{
    if (len < IPV4_HEADER_MIN_BYTES) {
        return false;
    }
    const size_t header = (packet[0] & 0x0Fu) * 4u;
    if (header < IPV4_HEADER_MIN_BYTES || len < header + LINK_ECHO_HEADER_BYTES ||
        packet[IPV4_PROTOCOL_AT] != PROTOCOL_ICMP) {
        return false;
    }
    const uint8_t *message = packet + header;
    if (message[0] != ECHO_REPLY || get16(message + 4) != id) {
        return false;
    }
    *number = get16(message + 6);
    return true;
}

void link_burst_start(link_burst_t *burst, uint16_t first, int64_t now_ms)
{
    memset(burst, 0, sizeof(*burst));
    burst->next = first;
    burst->began_ms = now_ms;
}

bool link_burst_next(link_burst_t *burst, int64_t now_ms, uint16_t *number)
{
    for (int i = 0; i < NET_LINK_WINDOW; i++) {
        if (burst->way[i].flying && now_ms - burst->way[i].sent_ms >= NET_LINK_LOST_MS) {
            burst->way[i].flying = false;
            burst->lost++;
        }
    }
    for (int i = 0; i < NET_LINK_WINDOW; i++) {
        if (!burst->way[i].flying) {
            burst->way[i].flying = true;
            burst->way[i].number = burst->next;
            burst->way[i].sent_ms = now_ms;
            *number = burst->next++;
            return true;
        }
    }
    return false;
}

static bool on_its_way(const link_burst_t *burst, uint16_t number)
{
    for (int i = 0; i < NET_LINK_WINDOW; i++) {
        if (burst->way[i].flying && burst->way[i].number == number) {
            return true;
        }
    }
    return false;
}

void link_burst_answered(link_burst_t *burst, uint16_t number)
{
    if (!on_its_way(burst, number)) {
        return;
    }
    burst->answered++;
    for (int i = 0; i < NET_LINK_WINDOW; i++) {
        /* How long before this one it went: numbers go round. */
        const uint16_t before = (uint16_t)(number - burst->way[i].number);
        if (burst->way[i].flying && before <= UINT16_MAX / 2) {
            burst->way[i].flying = false;
            burst->lost += before != 0 ? 1 : 0;
        }
    }
}

bool link_burst_over(const link_burst_t *burst, int64_t now_ms)
{
    return burst->answered >= NET_LINK_ECHOES ||
           now_ms - burst->began_ms >= NET_LINK_BURST_MAX_MS;
}

int32_t link_burst_carried(const link_burst_t *burst, int64_t now_ms)
{
    const int64_t lasted_ms = now_ms > burst->began_ms ? now_ms - burst->began_ms : 1;
    const int64_t costs_ms = lasted_ms + (int64_t)burst->lost * NET_LINK_LOSS_COST_MS;
    return (int32_t)((int64_t)burst->answered * LINK_ECHO_BYTES * 1000 / costs_ms);
}
