package com.lia.assistant;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import com.getcapacitor.annotation.ActivityCallback;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * The web layer's only door into the shell.
 *
 * Deliberately small: the setup screen is a bundled HTML page and the sign-in
 * flow is the web app's own, so layout, wording, six languages and
 * accessibility stay where the rest of the product's do. What is left here is
 * what a page genuinely cannot do — reach the network without CORS, ask for the
 * local network a self-hosted server may live on, remember an origin across
 * launches, rebuild the bridge, and hand a URL to the system browser.
 */
@CapacitorPlugin(
    name = "LiaShell",
    permissions = {
        @Permission(strings = { Manifest.permission.POST_NOTIFICATIONS }, alias = LiaShellPlugin.NOTIFICATIONS),
        @Permission(strings = { LocalNetworkAccess.PERMISSION }, alias = LiaShellPlugin.LOCAL_NETWORK)
    }
)
public class LiaShellPlugin extends Plugin {
    private final WorldImageShare imageShare = new WorldImageShare();

    /** Long enough for a home server behind a tunnel, short enough to fail visibly. */
    private static final int PROBE_TIMEOUT_MS = 8000;

    /** Alias of the runtime notification permission Android 13 introduced. */
    static final String NOTIFICATIONS = "notifications";

    /** Alias of the local network permission Android 17 enforces on an app targeting it. */
    static final String LOCAL_NETWORK = "localNetwork";

    /** The one reason a failed probe names: the person can grant it, and nothing else they can do. */
    private static final String LOCAL_NETWORK_DENIED = "local_network_denied";

    /**
     * Report the configured origin, what this shell can do, and what it may show.
     *
     * <p>A WebView has no {@code Notification}, so the page cannot read the permission it would
     * read in a browser: the shell says it here, in the page's own vocabulary
     * ({@code NotificationPermission}). Without it the settings switch could never show a device
     * that IS enrolled (measured 2026-12-19: registered on the server, switch off).
     *
     * @param call Resolves with {@code {url: string|null, capabilities: {...},
     *     permissions: {notifications: "granted"|"default"}}}.
     */
    @PluginMethod
    public void get(PluginCall call) {
        JSObject result = new JSObject();
        result.put("url", ServerUrlStore.read(getContext()));
        JSObject capabilities = new JSObject();
        capabilities.put("shareImage", 1);
        capabilities.put("serverFiles", 1);
        capabilities.put("frameLinks", 1);
        result.put("capabilities", capabilities);
        JSObject permissions = new JSObject();
        // "default", never "denied": registerPush can still ask, and says so when Android refuses.
        permissions.put(
            "notifications",
            NotificationManagerCompat.from(getContext()).areNotificationsEnabled() ? "granted" : "default"
        );
        result.put("permissions", permissions);
        call.resolve(result);
    }

    /**
     * Keep the server's API in the WebView, the one place that holds the session.
     *
     * <p>Production serves the API on a sibling host, which Capacitor would hand to the system
     * browser: measured, a file link then answered that browser with no session at all. Kept
     * here, the file reaches {@link ShellFiles} with the name and type the response gives.
     *
     * @param url The address asked for.
     * @return False to keep it here; null to leave the decision to Capacitor.
     */
    @Override
    public Boolean shouldOverrideLoad(Uri url) {
        String server = ShellFiles.serverHost(getContext());
        return ShellLinkRules.isServerApi(server, url.getHost(), url.getPath()) ? Boolean.FALSE : null;
    }

    /** Receive only a bounded already-previewed JPEG, never a filesystem path. */
    @PluginMethod
    public void shareImage(PluginCall call) { imageShare.share(this, call); }

    /**
     * Settle the share once the chooser returns.
     *
     * <p>{@code startActivityForResult} saved the call on the bridge so this
     * callback could find it again, and resolving does not unsave it: unreleased,
     * every share stayed on the bridge for the rest of the session, each with its
     * ~2.8 MB base64 payload (which {@link WorldImageShare} now also drops as soon
     * as it is decoded).
     *
     * @param call The saved share call, or null when the bridge no longer holds it.
     * @param result The chooser's result, which says nothing reliable (see below).
     */
    @ActivityCallback
    private void imageShared(PluginCall call, ActivityResult result) {
        imageShare.finished();
        // Android does not reliably report target publication or user cancellation.
        if (call != null) {
            JSObject response = new JSObject();
            response.put("status", "offered");
            call.resolve(response);
            getBridge().releaseCall(call);
        }
    }

    @Override
    protected void handleOnDestroy() {
        imageShare.destroy();
        super.handleOnDestroy();
    }

    /**
     * Ask an origin whether a LIA lives there — from the NATIVE side.
     *
     * <p>This check cannot run in the page. The setup screen is served from the
     * shell's own local origin, so calling the server from JavaScript is a
     * cross-origin request, and the API's {@code CORS_ORIGINS} names the web app
     * — never a shell. Every correctly configured server would have been
     * reported unreachable. A native client has no such notion.
     *
     * <p>A server on the person's own network needs Android 17's local network permission, the
     * WebView's traffic included: it is asked for here, where the person is setting the shell up,
     * and the probe runs whatever the answer — the connection decides, never the guess about the
     * address.
     *
     * @param call Expects {@code {url: string}}; resolves with
     *     {@code {ok: boolean, status: number, reason?: "local_network_denied"}}.
     */
    @PluginMethod
    public void probe(PluginCall call) {
        // Off the main thread: Android throws NetworkOnMainThreadException, and
        // deciding whether the address is local takes a DNS lookup too.
        getBridge()
            .execute(() -> {
                String origin = originOf(call);
                if (origin == null) {
                    return;
                }
                if (LocalNetworkAccess.isMissingFor(getContext(), origin)) {
                    requestPermissionForAlias(LOCAL_NETWORK, call, "afterLocalNetworkPermission");
                    return;
                }
                runProbe(call, origin);
            });
    }

    /**
     * Probe once the person has answered the local network prompt, whatever the answer.
     *
     * @param call The original call, resumed by Capacitor.
     */
    @PermissionCallback
    private void afterLocalNetworkPermission(PluginCall call) {
        getBridge()
            .execute(() -> {
                String origin = originOf(call);
                if (origin != null) {
                    runProbe(call, origin);
                }
            });
    }

    /**
     * The origin a probe call names, or null once the call is rejected for it.
     *
     * @param call Expects {@code {url: string}}.
     * @return The normalised origin, or null.
     */
    private String originOf(PluginCall call) {
        try {
            return ServerUrlStore.normalise(call.getString("url"));
        } catch (IllegalArgumentException e) {
            call.reject(e.getMessage(), "INVALID_SERVER_URL");
            return null;
        }
    }

    /**
     * Ask the origin's health route, and resolve the call with what answered.
     *
     * @param call The probe call.
     * @param origin The normalised origin.
     */
    private void runProbe(PluginCall call, String origin) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(origin + "/api/v1/health").openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(PROBE_TIMEOUT_MS);
            connection.setReadTimeout(PROBE_TIMEOUT_MS);
            connection.setInstanceFollowRedirects(true);
            int status = connection.getResponseCode();

            JSObject result = new JSObject();
            result.put("ok", status >= 200 && status < 300);
            result.put("status", status);
            call.resolve(result);
        } catch (Exception e) {
            // Unreachable, wrong host, bad certificate: all one answer, because
            // the person can do one thing about any of them. The exception is
            // a refused local network permission, which only they can grant.
            JSObject result = new JSObject();
            result.put("ok", false);
            result.put("status", 0);
            if (LocalNetworkAccess.isMissingFor(getContext(), origin)) {
                result.put("reason", LOCAL_NETWORK_DENIED);
            }
            call.resolve(result);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    /**
     * Store an origin and report the normalised value.
     *
     * <p>Rejection is a normal outcome, not an error to swallow: the setup
     * screen shows the reason, which is the only moment a typo is still cheap
     * to fix.
     *
     * @param call Expects {@code {url: string}}; resolves with the stored origin.
     */
    @PluginMethod
    public void set(PluginCall call) {
        String url = call.getString("url");
        try {
            String stored = ServerUrlStore.write(getContext(), url);
            JSObject result = new JSObject();
            result.put("url", stored);
            call.resolve(result);
        } catch (IllegalArgumentException e) {
            call.reject(e.getMessage(), "INVALID_SERVER_URL");
        }
    }

    /**
     * Hand a URL to the system browser.
     *
     * <p>Provider sign-in cannot run in a WebView — both engines are refused
     * with {@code disallowed_useragent} — so the flow has to leave the app.
     * What brings the user back is the {@code lia://auth-callback} deep link
     * declared in the manifest.
     *
     * @param call Expects {@code {url: string}}; resolves once the browser is
     *     asked to open it.
     */
    @PluginMethod
    public void openExternal(PluginCall call) {
        String url = call.getString("url");
        if (url == null || !(url.startsWith("https://") || url.startsWith("http://"))) {
            // Only ever an http(s) URL: handing an arbitrary scheme to
            // ACTION_VIEW would let the page start any other application.
            call.reject("url must be http(s)", "INVALID_URL");
            return;
        }
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            getContext().startActivity(intent);
            call.resolve();
        } catch (Exception e) {
            call.reject("no browser available", "NO_BROWSER");
        }
    }


    /**
     * Forget the configured origin.
     *
     * <p>Separate from {@link #set} on purpose: {@code set} validates and
     * stores an address, and letting it also mean "erase" when handed nothing
     * would weaken the one check standing between a typo and an app that never
     * loads.
     *
     * @param call Resolves once the origin is forgotten.
     */
    @PluginMethod
    public void forget(PluginCall call) {
        ServerUrlStore.clear(getContext());
        call.resolve();
    }

    /**
     * Obtain a push token for whichever Firebase project this server owns.
     *
     * <p>The web layer hands over the whole {@code /notifications/push-config}
     * payload and each platform reads its own half, so the page never has to
     * know which one it is running on.
     *
     * <p>Android 13 made notifications a runtime permission. Asking is the
     * first step, and a refusal is a normal answer — the caller gets a null
     * token and can say so, rather than a token nothing will ever display.
     *
     * @param call Expects the push configuration; resolves with
     *     {@code {token: string|null, deviceType: "android", reason?: string}}.
     */
    @PluginMethod
    public void registerPush(PluginCall call) {
        if (call.getObject("android") == null) {
            // Configuration BEFORE permission. Asking first meant a user whose
            // server offers no push was prompted for a permission nothing
            // would ever use — surfaced by the shell bench, which sat waiting
            // on that dialog for a human finger that never came.
            resolveNoToken(call, "not_configured");
            return;
        }
        if (
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(getContext(), Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissionForAlias(NOTIFICATIONS, call, "afterNotificationPermission");
            return;
        }
        fetchPushToken(call);
    }

    /**
     * Continue once the user has answered the permission prompt.
     *
     * @param call The original call, resumed by Capacitor.
     */
    @PermissionCallback
    private void afterNotificationPermission(PluginCall call) {
        if (getPermissionState(NOTIFICATIONS) != com.getcapacitor.PermissionState.GRANTED) {
            resolveNoToken(call, "permission_denied");
            return;
        }
        fetchPushToken(call);
    }

    /**
     * Read the Android half of the configuration and ask Firebase for a token.
     *
     * @param call The call to resolve.
     */
    private void fetchPushToken(PluginCall call) {
        JSObject android = call.getObject("android");
        if (android == null) {
            // Already answered by registerPush before any permission prompt;
            // kept as defence in depth for any future caller of this helper.
            resolveNoToken(call, "not_configured");
            return;
        }

        PushRegistrar.fetchToken(
            getContext(),
            android.getString("app_id"),
            android.getString("api_key"),
            android.getString("project_id"),
            android.getString("sender_id"),
            new PushRegistrar.TokenCallback() {
                @Override
                public void onToken(String token) {
                    JSObject result = new JSObject();
                    result.put("token", token);
                    result.put("deviceType", "android");
                    call.resolve(result);
                }

                @Override
                public void onFailure(String reason) {
                    resolveNoToken(call, reason);
                }
            }
        );
    }

    /**
     * Report that there is no token, and why.
     *
     * <p>Resolved rather than rejected: "the user said no" and "this server has
     * no push" are outcomes the page displays, not failures it recovers from.
     *
     * @param call The call to resolve.
     * @param reason Machine-readable cause.
     */
    private void resolveNoToken(PluginCall call, String reason) {
        JSObject result = new JSObject();
        result.put("token", null);
        result.put("deviceType", "android");
        result.put("reason", reason);
        call.resolve(result);
    }

    /**
     * Rebuild the shell so a newly stored origin takes effect.
     *
     * <p>The server URL is read when the bridge is BUILT, and a bridge is built
     * once per activity. Recreating the activity is what applies it — reloading
     * the WebView would only reload the setup screen.
     *
     * @param call Resolves once the restart is scheduled.
     */
    @PluginMethod
    public void restart(PluginCall call) {
        call.resolve();
        getActivity().runOnUiThread(() -> getActivity().recreate());
    }
}
