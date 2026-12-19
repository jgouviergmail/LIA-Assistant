/*
 * voice_link - a LiveKit peer is stopped before it is freed.
 *
 * The SDK frees its peers in two places: after stopping them (its engine closing a session),
 * and without stopping them (engine_destroy(), when a room is destroyed before its engine has
 * handled the close; livekit_room_destroy() itself closes and destroys at once). A peer freed
 * while its task runs crashed the device at the end of a session (17/12: lk_peer_pub calling
 * through a freed object, after the remote end had closed the connection and the peer was
 * rebuilding it). voice_link.c waits for the engine's own closing; this wrap of peer_destroy()
 * (-Wl,--wrap, CMakeLists.txt) makes the other path safe as well: peer_disconnect() ends the
 * peer's task, waits for it, closes its connection, and does nothing for a peer already stopped.
 */
#include <stddef.h>

/* The SDK's private peer interface (managed_components/livekit__livekit/core/peer.h, the version
 * dependencies.lock pins): a handle, and an error code that is an int-sized enumeration. */
typedef void *peer_handle_t;
typedef int peer_err_t;

peer_err_t peer_disconnect(peer_handle_t handle);
peer_err_t __real_peer_destroy(peer_handle_t handle);
peer_err_t __wrap_peer_destroy(peer_handle_t handle);

peer_err_t __wrap_peer_destroy(peer_handle_t handle)
{
    if (handle != NULL) {
        peer_disconnect(handle);
    }
    return __real_peer_destroy(handle);
}
