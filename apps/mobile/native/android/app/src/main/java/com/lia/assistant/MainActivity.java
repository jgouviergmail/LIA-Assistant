package com.lia.assistant;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import androidx.activity.EdgeToEdge;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.ContextCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;

/**
 * The shell's entry point: which server to show, where a link, a tapped notification or the back
 * gesture leads, and not losing the session.
 */
public class MainActivity extends BridgeActivity {

    /** Scheme the manifest registers for the sign-in return trip. */
    private static final String DEEP_LINK_SCHEME = "lia";

    /**
     * Bundled page shown when a navigation to the server fails.
     *
     * <p>Must match {@code server.errorPath} in capacitor.config.json: the JSON
     * governs the unconfigured state (bridge built from the file), this
     * constant governs the configured one (bridge built from the Builder).
     */
    private static final String OFFLINE_ERROR_PATH = "offline.html";

    /**
     * Where each deep-link host puts the user.
     *
     * <p>A map rather than one constant because three flows come home this way
     * — provider sign-in, connector authorization, MCP authorization — and a
     * fourth would otherwise be a fourth branch. The PATHS are fixed here on
     * purpose: a link that carried its own destination would let whoever claims
     * the scheme choose where the WebView goes next, and a custom scheme must
     * be assumed interceptable (App Links pin domains at build time, and one
     * published app serves every self-hosted server).
     */
    private static final java.util.Map<String, String> DEEP_LINK_PAGES = java.util.Map.of(
        "auth-callback",
        "/native-auth",
        "connector-callback",
        "/dashboard/settings",
        "mcp-callback",
        "/dashboard/settings"
    );

    /**
     * The action a push names for its tap ({@code click_action}, ADR-051).
     *
     * <p>Firebase opens {@code new Intent(click_action)} inside this package when the person taps
     * a notification; the manifest's filter is what makes that intent reach this activity. Without
     * it the tap resolved to nothing at all (measured 2026-12-18).
     */
    private static final String NOTIFICATION_ACTION = "OPEN_CHAT";

    /** Extra holding the page a push opens: Firebase copies the push's data into the tap's extras. */
    private static final String NOTIFICATION_URL_EXTRA = "url";

    /**
     * Android 17's local network prompt, for a server stored before the shell targeted it.
     *
     * <p>Registered at construction, as the platform requires. Granted after the WebView already
     * tried — and timed out — the activity is rebuilt, which retries the server.
     */
    private final ActivityResultLauncher<String> localNetworkRequest = registerForActivityResult(
        new ActivityResultContracts.RequestPermission(),
        granted -> {
            if (granted && !isFinishing()) {
                recreate();
            }
        }
    );

    @Override
    public void onCreate(Bundle savedInstanceState) {
        // Before super: onCreate builds the bridge, and a plugin registered
        // afterwards would never be part of it.
        registerPlugin(LiaShellPlugin.class);
        super.onCreate(savedInstanceState);
        // Capacitor 9's own MainActivity template, carried over: the window draws
        // behind transparent system bars on every Android version, and Capacitor's
        // SystemBars pads the web app out from under them natively (the app is
        // not viewport-fit=cover; the bundled pages are, and pad themselves with
        // env(safe-area-inset-*)).
        EdgeToEdge.enable(this);
        // Capacitor handles no back gesture without its App plugin, which this
        // shell does not ship (its core registers no OnBackPressedCallback):
        // every back left the app, whatever the page's history held — measured
        // by the shell bench on the shell of 2026-12-18.
        getOnBackPressedDispatcher().addCallback(this, new WebHistoryBack());
    }

    /**
     * Back walks the page's own history first, then leaves the way the platform would.
     */
    private final class WebHistoryBack extends OnBackPressedCallback {

        WebHistoryBack() {
            super(true);
        }

        @Override
        public void handleOnBackPressed() {
            WebView view = bridge != null ? bridge.getWebView() : null;
            // The offline page ends a failed navigation: going back would replay
            // that navigation and land here again, so it leaves instead.
            if (view != null && view.canGoBack() && !isOnOfflinePage()) {
                view.goBack();
                return;
            }
            setEnabled(false);
            getOnBackPressedDispatcher().onBackPressed();
            setEnabled(true);
        }
    }

    /**
     * Point the WebView at this installation's server, when it has one.
     *
     * <p>Without a stored origin the bridge falls back to the bundled assets —
     * the setup screen — because `capacitor.config.json` names `www` as its
     * webDir and supplies no server URL.
     */
    @Override
    protected void load() {
        String serverUrl = ServerUrlStore.read(this);
        if (serverUrl != null && !serverUrl.isEmpty()) {
            // The Builder starts from NOTHING — it does not read
            // capacitor.config.json. Every server.* value the JSON declares has
            // to be carried across by hand here, or it silently disappears in
            // exactly the state where the app is actually used. Found the hard
            // way: errorPath was dropped, so the offline screen never loaded
            // once a server was configured — the only state where it matters.
            // (iOS is immune: instanceDescriptor() starts from the PARSED
            // config and only overrides serverURL.) Guarded by
            // apps/api/tests/unit/test_mobile_shell_pages_guard.py.
            //
            // The Builder's own defaults are not the file's either: it logs every
            // plugin call with its data (an OAuth address, a push configuration, a
            // photo in base64) in release builds too, and leaves the WebView
            // unfocused. Those two are read from the parsed file, which resolves
            // them the way the unconfigured state does.
            CapConfig declared = CapConfig.loadDefault(this);
            this.config = new CapConfig.Builder(this)
                .setServerUrl(serverUrl)
                .setErrorPath(OFFLINE_ERROR_PATH)
                .setLoggingEnabled(declared.isLoggingEnabled())
                .setInitialFocus(declared.isInitialFocus())
                .create();
        }
        super.load();

        // The offline screen cannot use the Capacitor bridge: with a REMOTE
        // server configured, Android injects the bridge only into that
        // origin's documents, never into the local errorPath page — measured
        // by the shell bench, whose first real run found both buttons dead
        // (`window.Capacitor` undefined; iOS is immune, WKUserScript injects
        // on every navigation). A JavascriptInterface is the platform's own
        // mechanism for exactly this, and it survives navigations.
        if (bridge != null && bridge.getWebView() != null) {
            WebView view = bridge.getWebView();
            view.addJavascriptInterface(new OfflineActions(), "LiaOffline");
            // What the WebView leaves to its host: a file the server sends, and a window a
            // link asks for (ADR-369, lot 13). Both measured dropped without these lines.
            view.setDownloadListener(new ShellFiles(this));
            view.getSettings().setSupportMultipleWindows(true);
            view.setWebChromeClient(new ShellChromeClient(bridge));
        }
        alignGeolocationGrant(serverUrl);

        if (serverUrl != null && !serverUrl.isEmpty()) {
            askForLocalNetworkIfNeeded(serverUrl);
        }

        // A deep link can also be what STARTED the app: the system browser may
        // have reclaimed the shell during the OAuth dance (low memory), and the
        // return trip then arrives on the LAUNCH intent, not onNewIntent. iOS
        // has this covered upstream — Capacitor's SceneDelegateProxy defers the
        // cold-start URL until plugins are registered — Android does not, and
        // without this the sign-in code was silently dropped exactly when the
        // device was under pressure. A notification tap on a stopped app arrives
        // the same way.
        handleIntent(getIntent());
    }

    /**
     * The two actions the offline screen needs, without the bridge.
     *
     * <p>An added interface is visible to EVERY page this WebView loads — the
     * user's own server included — so each method re-checks, on the UI thread,
     * that the caller IS the bundled offline page. Without that guard, any
     * script on the remote origin could silently un-configure the app.
     */
    private class OfflineActions {

        /** Rebuild the bridge, which retries the configured server. */
        @JavascriptInterface
        public void retry() {
            runOnUiThread(() -> {
                if (isOnOfflinePage()) {
                    recreate();
                }
            });
        }

        /** Forget the stored server and return to the setup screen. */
        @JavascriptInterface
        public void forget() {
            runOnUiThread(() -> {
                if (isOnOfflinePage()) {
                    ServerUrlStore.clear(MainActivity.this);
                    recreate();
                }
            });
        }
    }

    /**
     * Keep the WebView's own geolocation grant equal to the app's Android permission.
     *
     * <p>The page decides from its Permissions API whether it may read a position, and the WebView
     * answers {@code granted} only for an origin it KEPT a grant for ({@link ShellChromeClient}
     * keeps one from now on). A permission held without one — granted by an older shell, which
     * kept nothing, or in Android's settings while LIA was away — would read {@code prompt}, and
     * the page asks for nothing while it does: the server's origin is allowed here. The other way,
     * a kept grant outlives the Android permission (measured: {@code granted} read, the position
     * refused once the permission was revoked), so every kept grant goes when the app holds none.
     *
     * <p>Called after the load and on every resume, once the WebView exists. Both run on the main
     * thread, the one the WebView answers the page on, before it can answer its first question.
     *
     * @param serverUrl The stored origin; may be null on the setup screen.
     */
    private void alignGeolocationGrant(String serverUrl) {
        if (bridge == null || bridge.getWebView() == null) {
            return;
        }
        GeolocationPermissions grants = GeolocationPermissions.getInstance();
        boolean held =
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) ==
                PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) ==
                PackageManager.PERMISSION_GRANTED;
        if (!held) {
            grants.clearAll();
            return;
        }
        if (serverUrl != null && !serverUrl.isEmpty()) {
            grants.allow(serverUrl);
        }
    }

    /**
     * Ask for the local network permission when the stored server needs it and it is not held.
     *
     * <p>Since the shell targets Android 17, a server on the person's own network is unreachable
     * without {@code ACCESS_LOCAL_NETWORK} — the WebView inherits the app's state, and the load
     * simply times out. The setup screen asks when a server is first configured; this asks for one
     * stored by an older shell, which held the permission implicitly, or after a revocation. The
     * lookup runs off the main thread; the prompt, on it.
     *
     * @param serverUrl The stored origin.
     */
    private void askForLocalNetworkIfNeeded(String serverUrl) {
        if (!LocalNetworkAccess.isBlocked(this)) {
            return;
        }
        new Thread(
            () -> {
                if (!LocalNetworkAccess.isMissingFor(this, serverUrl)) {
                    return;
                }
                runOnUiThread(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        localNetworkRequest.launch(LocalNetworkAccess.PERMISSION);
                    }
                });
            },
            "lia-local-network"
        ).start();
    }

    /**
     * Whether the WebView currently shows the bundled offline page.
     *
     * <p>UI thread only: {@link WebView#getUrl()} requires it.
     *
     * @return True only for the errorPath page on the local origin.
     */
    private boolean isOnOfflinePage() {
        WebView view = bridge != null ? bridge.getWebView() : null;
        String url = view != null ? view.getUrl() : null;
        return url != null && url.startsWith("https://localhost/") && url.contains(OFFLINE_ERROR_PATH);
    }

    /**
     * Bring a provider sign-in back into the WebView.
     *
     * <p>The system browser finished the flow and the operating system handed
     * us {@code lia://auth-callback?code=…}. That code is not a session: it is
     * spent by the web layer, from the WebView, against the verifier it kept —
     * so all this does is put the WebView on the page that knows how.
     *
     * <p>The activity is {@code singleTask}, so a running shell receives this
     * here rather than being started afresh — a notification tap included.
     *
     * @param intent The intent that resumed us.
     */
    @Override
    public void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleIntent(intent);
    }

    /**
     * Route an intent that started or resumed us: a notification tap, or a deep link.
     *
     * @param intent The intent; may be null.
     */
    private void handleIntent(Intent intent) {
        if (intent != null && NOTIFICATION_ACTION.equals(intent.getAction())) {
            handleNotificationTap(intent);
            return;
        }
        handleDeepLink(intent);
    }

    /**
     * Open the page a tapped notification names, on the configured server.
     *
     * <p>The page is the push's {@code url} when it is one of the dashboard's, the chat
     * otherwise ({@link ShellLinkRules#notificationPath}) — the rule the service worker applies to
     * the same tap in a browser. The intent is CONSUMED first, like a deep link's: {@code
     * recreate()} replays the launch intent, and the tap would open its page again on every retry.
     *
     * @param intent The tap's intent.
     */
    private void handleNotificationTap(Intent intent) {
        String requested = intent.getStringExtra(NOTIFICATION_URL_EXTRA);
        intent.setAction(Intent.ACTION_MAIN);
        intent.removeExtra(NOTIFICATION_URL_EXTRA);

        String serverUrl = ServerUrlStore.read(this);
        if (serverUrl == null || serverUrl.isEmpty()) {
            // A push for a server this installation no longer knows: the setup
            // screen stays, which is where the person is anyway.
            return;
        }
        String page = ShellLinkRules.notificationPath(requested);
        // The path alone, never the query: it names a conversation.
        String path = page.split("[?#]", 2)[0];
        navigate(serverUrl + page, "notification tap navigating, page=" + path);
    }

    /**
     * Navigate the WebView to the page a deep link names, if it names one.
     *
     * <p>Shared between the warm path ({@link #onNewIntent}) and the cold one
     * (the launch intent, read at the end of {@link #load()}): the OS delivers
     * the same link through whichever door matches the app's state, and only
     * one of the two ever fires for a given arrival.
     *
     * <p>The intent's data is CONSUMED afterwards. {@code recreate()} — which
     * the offline screen's retry and forget both use — replays the launch
     * intent through {@code onCreate}, and replaying a sign-in link would
     * navigate to a code that was already spent.
     *
     * @param intent The intent that started or resumed us; may be null.
     */
    private void handleDeepLink(Intent intent) {
        Uri data = intent != null ? intent.getData() : null;
        if (data == null || !DEEP_LINK_SCHEME.equals(data.getScheme())) {
            return;
        }
        // Host only, NEVER the query: it carries the single-use sign-in code.
        Log.d("LiaShell", "deep link received, host=" + data.getHost());

        String serverUrl = ServerUrlStore.read(this);
        if (serverUrl == null || serverUrl.isEmpty()) {
            // No server yet: a sign-in cannot have started, so this link is not
            // ours to act on.
            return;
        }

        // The query is carried across verbatim — the code and any error the
        // provider reported. Building the target here rather than in the page
        // keeps the WebView from ever seeing the custom-scheme URL itself.
        String page = DEEP_LINK_PAGES.get(data.getHost());
        if (page == null) {
            // A host we do not serve. Navigating anywhere would be guessing.
            return;
        }

        intent.setData(null);

        String query = data.getEncodedQuery();
        navigate(serverUrl + page + (query != null ? "?" + query : ""), "deep link navigating, page=" + page);
    }

    /**
     * Put the WebView on an address of the configured server.
     *
     * @param target The full address.
     * @param logLine What the shell's log says of it: never a query, which may carry a code or an id.
     */
    private void navigate(String target, String logLine) {
        WebView view = bridge != null ? bridge.getWebView() : null;
        if (view == null) {
            Log.d("LiaShell", "navigation dropped: no webview yet");
            return;
        }
        Log.d("LiaShell", logLine);
        view.post(() -> view.loadUrl(target));
    }

    /**
     * Write the cookie store to disk before this app can be reclaimed.
     *
     * <p>Measured on Android 16 / WebView 133: Chromium flushes its cookie jar
     * on a ~30 s timer and Capacitor calls {@code flush()} nowhere. A restart 28
     * seconds after sign-in LOST the session; the same restart at 60 seconds
     * kept it. Without this line a user who signs in and leaves is signed out —
     * which is exactly when someone backgrounds an app.
     *
     * <p>Reproduce the hazard with
     * {@code task mobile:probe:android -- --settle 25000}.
     */
    @Override
    public void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }

    /**
     * A location permission granted or withdrawn in Android's settings while LIA was away shows on
     * return: the page's next question reads it ({@link #alignGeolocationGrant}).
     */
    @Override
    public void onResume() {
        super.onResume();
        alignGeolocationGrant(ServerUrlStore.read(this));
    }
}
