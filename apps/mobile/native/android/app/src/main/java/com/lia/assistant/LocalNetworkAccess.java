package com.lia.assistant;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import androidx.core.content.ContextCompat;
import java.net.InetAddress;
import java.net.UnknownHostException;

/**
 * Whether reaching the configured server needs Android 17's local network permission.
 *
 * <p>An app targeting Android 17 (API 37) starts blocked from every local network address, and its
 * WebView inherits that state: a LIA served on the person's own network would never load — the
 * connection simply times out — until {@code ACCESS_LOCAL_NETWORK} is granted. Below Android 17,
 * or targeting below 37, the {@code INTERNET} permission still grants it implicitly.
 *
 * <p>The decision is the server's ADDRESS, which takes a DNS lookup: never call this on the main
 * thread.
 */
final class LocalNetworkAccess {

    /** Android 17, where the protection applies to an app targeting it. */
    static final int ENFORCED_FROM_SDK = Build.VERSION_CODES.CINNAMON_BUN;

    /** The runtime permission, in the {@code NEARBY_DEVICES} group. */
    static final String PERMISSION = Manifest.permission.ACCESS_LOCAL_NETWORK;

    private LocalNetworkAccess() {}

    /**
     * Whether the permission is enforced here and not held.
     *
     * @param context Any context.
     * @return True when local network traffic is blocked for this app right now.
     */
    static boolean isBlocked(Context context) {
        return (
            Build.VERSION.SDK_INT >= ENFORCED_FROM_SDK &&
            ContextCompat.checkSelfPermission(context, PERMISSION) != PackageManager.PERMISSION_GRANTED
        );
    }

    /**
     * Whether reaching an origin needs the permission this app does not hold.
     *
     * <p>A name the lookup cannot resolve answers false: the connection, not this guess, reports
     * an unreachable server.
     *
     * @param context Any context.
     * @param origin The server's origin, as {@link ServerUrlStore} keeps it.
     * @return True when the server is on the local network and the permission is missing.
     */
    static boolean isMissingFor(Context context, String origin) {
        if (origin == null || !isBlocked(context)) {
            return false;
        }
        String host = Uri.parse(origin).getHost();
        if (ShellLinkRules.isLocalNetworkName(host)) {
            return true;
        }
        try {
            for (InetAddress address : InetAddress.getAllByName(host)) {
                if (ShellLinkRules.isLocalNetworkAddress(address)) {
                    return true;
                }
            }
        } catch (UnknownHostException | SecurityException unresolved) {
            return false;
        }
        return false;
    }
}
