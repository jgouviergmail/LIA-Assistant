package com.lia.assistant;

import java.io.UnsupportedEncodingException;
import java.net.Inet4Address;
import java.net.Inet6Address;
import java.net.InetAddress;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Which way an address goes, what a file is called, which page a notification opens, and which
 * addresses are the local network's.
 *
 * <p>Pure, so the JVM tests hold it: {@link ShellFiles}, {@link ShellChromeClient},
 * {@link LocalNetworkAccess} and {@link MainActivity} only apply what it decides. One published app serves every self-hosted server, so nothing here names a
 * host: "the server" is whatever the person typed at first launch.
 */
final class ShellLinkRules {

    /** Every route of a LIA API starts here, on whichever host it is served. */
    private static final String API_PREFIX = "/api/v1/";

    /** What may leave for another application: never {@code intent:}, {@code file:} and the like. */
    private static final Set<String> OUTSIDE_SCHEMES = Set.of("http", "https", "mailto");

    /** The name a response gives in UTF-8 (RFC 6266), beside its plain ASCII one. */
    private static final Pattern ENCODED_NAME =
        Pattern.compile("filename\\*=UTF-8''([^;\\s]+)", Pattern.CASE_INSENSITIVE);

    /** Where a notification tap lands when its push names no page the shell may open. */
    static final String NOTIFICATION_FALLBACK_PATH = "/dashboard/chat";

    /**
     * The pages a notification may open: the dashboard, in any of the app's languages.
     *
     * <p>The same rule as {@code notificationTarget} in the web app's service worker
     * ({@code apps/web/public/firebase-messaging-sw.js}), so a tap lands on the same page in the
     * shell as in the browser.
     */
    private static final Pattern NOTIFICATION_PATH =
        Pattern.compile("^/(?:(?:fr|en|es|de|it|zh)/)?dashboard(?:/.*)?$");

    private ShellLinkRules() {}

    /**
     * The page a notification tap opens, as a path of the configured server.
     *
     * <p>The server writes the address a push carries, and the tap still never leaves the person's
     * own server: anything with a scheme or a host, anything outside the dashboard, or anything
     * unreadable opens the chat instead.
     *
     * @param url The {@code url} the push carried; may be null.
     * @return A path starting with {@code /}, with its query and fragment.
     */
    static String notificationPath(String url) {
        if (url == null || url.isEmpty()) {
            return NOTIFICATION_FALLBACK_PATH;
        }
        URI uri;
        try {
            uri = new URI(url).normalize();
        } catch (URISyntaxException unreadable) {
            return NOTIFICATION_FALLBACK_PATH;
        }
        String path = uri.getRawPath();
        if (
            uri.getScheme() != null ||
            uri.getRawAuthority() != null ||
            path == null ||
            !NOTIFICATION_PATH.matcher(path).matches()
        ) {
            return NOTIFICATION_FALLBACK_PATH;
        }
        String query = uri.getRawQuery();
        String fragment = uri.getRawFragment();
        return path + (query != null ? "?" + query : "") + (fragment != null ? "#" + fragment : "");
    }

    /**
     * Whether an address may be handed to another application.
     *
     * @param scheme The address's scheme; may be null.
     * @return True for a web or mail address alone.
     */
    static boolean mayLeave(String scheme) {
        return scheme != null && OUTSIDE_SCHEMES.contains(scheme.toLowerCase(Locale.ROOT));
    }

    /**
     * Whether a host is the server's, or a sibling under its domain.
     *
     * <p>Production serves the web and the API on two hosts of one registrable domain
     * ({@code lia.} and {@code lia-back.}), which the iOS shell requires anyway. No list of public
     * suffixes ships here: a wrong "yes" only keeps an address in the WebView, and a cookie still
     * reaches no host but its own.
     *
     * @param serverHost The configured server's host; may be null.
     * @param host The address's host; may be null.
     * @return True when both belong to the same site.
     */
    static boolean isSameSite(String serverHost, String host) {
        if (serverHost == null || host == null) {
            return false;
        }
        String server = serverHost.toLowerCase(Locale.ROOT);
        String other = host.toLowerCase(Locale.ROOT);
        if (server.equals(other) || server.endsWith("." + other) || other.endsWith("." + server)) {
            return true;
        }
        String parent = parentOf(server);
        return parent.contains(".") && parent.equals(parentOf(other));
    }

    /**
     * Whether an address is the server's API, which only the WebView can reach with the session.
     *
     * @param serverHost The configured server's host; may be null.
     * @param host The address's host; may be null.
     * @param path The address's path; may be null.
     * @return True when the address must stay in the WebView.
     */
    static boolean isServerApi(String serverHost, String host, String path) {
        return path != null && path.startsWith(API_PREFIX) && isSameSite(serverHost, host);
    }

    /**
     * The file name a response gives in UTF-8, without any path it may carry.
     *
     * @param contentDisposition The response's header; may be null.
     * @return The name, or null when it gives none or none that can be read.
     */
    static String encodedFileName(String contentDisposition) {
        if (contentDisposition == null) {
            return null;
        }
        Matcher found = ENCODED_NAME.matcher(contentDisposition);
        if (!found.find()) {
            return null;
        }
        try {
            String name = URLDecoder.decode(
                found.group(1).replace("+", "%2B"),
                StandardCharsets.UTF_8.name()
            );
            String base = name.substring(Math.max(name.lastIndexOf('/'), name.lastIndexOf('\\')) + 1);
            return base.isEmpty() ? null : base;
        } catch (IllegalArgumentException | UnsupportedEncodingException unreadable) {
            return null;
        }
    }

    /**
     * Whether an address is one of the local network's, which Android 17 lets an app targeting it
     * reach only with {@code ACCESS_LOCAL_NETWORK}.
     *
     * <p>The platform's page states the rule without listing ranges, so this names the ones a
     * self-hosted server is found on: the private IPv4 ranges, link-local, carrier-grade NAT
     * (100.64.0.0/10, where overlay VPNs such as Tailscale number their devices), and IPv6
     * unique-local and link-local. Loopback is not a local network. Asking where the platform
     * would not have needed it costs one prompt, and the connection still decides.
     *
     * @param address A resolved address; may be null.
     * @return True for an address of the local network.
     */
    static boolean isLocalNetworkAddress(InetAddress address) {
        if (address == null || address.isLoopbackAddress()) {
            return false;
        }
        if (address.isSiteLocalAddress() || address.isLinkLocalAddress()) {
            return true;
        }
        byte[] bytes = address.getAddress();
        if (address instanceof Inet4Address) {
            // 100.64.0.0/10: carrier-grade NAT.
            return (bytes[0] & 0xff) == 100 && (bytes[1] & 0xc0) == 0x40;
        }
        // fc00::/7: unique local addresses.
        return address instanceof Inet6Address && (bytes[0] & 0xfe) == 0xfc;
    }

    /**
     * Whether a host name is resolved on the local network itself (mDNS), which also needs the
     * permission — before any address exists to classify.
     *
     * @param host A host name; may be null.
     * @return True for a {@code .local} name.
     */
    static boolean isLocalNetworkName(String host) {
        if (host == null) {
            return false;
        }
        String name = host.toLowerCase(Locale.ROOT);
        if (name.endsWith(".")) {
            name = name.substring(0, name.length() - 1);
        }
        return name.endsWith(".local");
    }

    private static String parentOf(String host) {
        return host.substring(host.indexOf('.') + 1);
    }
}
