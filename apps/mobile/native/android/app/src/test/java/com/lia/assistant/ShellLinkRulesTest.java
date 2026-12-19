package com.lia.assistant;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import java.net.InetAddress;
import java.net.UnknownHostException;
import org.junit.Test;

/** Which way an address goes, what a file is called, which page a notification opens, what is local. */
public class ShellLinkRulesTest {

    private static final String SERVER = "lia.example.org";

    @Test
    public void onlyAWebOrMailAddressLeavesForAnotherApplication() {
        assertTrue(ShellLinkRules.mayLeave("https"));
        assertTrue(ShellLinkRules.mayLeave("HTTP"));
        assertTrue(ShellLinkRules.mayLeave("mailto"));
        assertFalse(ShellLinkRules.mayLeave("intent"));
        assertFalse(ShellLinkRules.mayLeave("file"));
        assertFalse(ShellLinkRules.mayLeave("javascript"));
        assertFalse(ShellLinkRules.mayLeave("about"));
        assertFalse(ShellLinkRules.mayLeave("blob"));
        assertFalse(ShellLinkRules.mayLeave(null));
    }

    @Test
    public void theServerAndItsApiAreOneSite() {
        assertTrue(ShellLinkRules.isSameSite(SERVER, SERVER));
        assertTrue(ShellLinkRules.isSameSite(SERVER, "LIA.example.org"));
        assertTrue(ShellLinkRules.isSameSite(SERVER, "lia-back.example.org"));
        assertTrue(ShellLinkRules.isSameSite("example.org", "api.example.org"));
        assertTrue(ShellLinkRules.isSameSite("api.example.org", "example.org"));
    }

    @Test
    public void aTopLevelDomainIsNoSite() {
        assertFalse(ShellLinkRules.isSameSite("example.org", "other.org"));
        assertFalse(ShellLinkRules.isSameSite("lia.example.org", "lia.other.org"));
        assertFalse(ShellLinkRules.isSameSite("localhost", "otherhost"));
    }

    @Test
    public void nothingIsTheSiteOfAServerNobodyNamed() {
        assertFalse(ShellLinkRules.isSameSite(null, SERVER));
        assertFalse(ShellLinkRules.isSameSite(SERVER, null));
    }

    @Test
    public void aSuffixThatIsNotADomainIsNoSite() {
        assertFalse(ShellLinkRules.isSameSite("example.org", "notexample.org"));
    }

    @Test
    public void aFileOfTheApiStaysInTheWebViewThatHoldsTheSession() {
        assertTrue(ShellLinkRules.isServerApi(SERVER, "lia-back.example.org", "/api/v1/files/x"));
        assertTrue(ShellLinkRules.isServerApi(SERVER, SERVER, "/api/v1/files/x"));
    }

    @Test
    public void anythingElseOfTheSiteKeepsItsWay() {
        assertFalse(ShellLinkRules.isServerApi(SERVER, "blog.example.org", "/post"));
        assertFalse(ShellLinkRules.isServerApi(SERVER, "other.org", "/api/v1/files/x"));
        assertFalse(ShellLinkRules.isServerApi(SERVER, SERVER, null));
    }

    @Test
    public void aNameInUtf8IsReadWhole() {
        assertEquals(
            "compte rendu été.pdf",
            ShellLinkRules.encodedFileName(
                "attachment; filename=\"compte rendu ete.pdf\"; "
                    + "filename*=UTF-8''compte%20rendu%20%C3%A9t%C3%A9.pdf"
            )
        );
    }

    @Test
    public void aNameKeepsNoPath() {
        assertEquals(
            "passwd",
            ShellLinkRules.encodedFileName("attachment; filename*=UTF-8''..%2F..%2Fetc%2Fpasswd")
        );
        assertEquals(
            "evil.txt",
            ShellLinkRules.encodedFileName("attachment; filename*=UTF-8''..%5Cevil.txt")
        );
    }

    @Test
    public void aHeaderWithNoEncodedNameLeavesTheDecisionToThePlatform() {
        assertNull(ShellLinkRules.encodedFileName("attachment; filename=\"plain.txt\""));
        assertNull(ShellLinkRules.encodedFileName(null));
    }

    @Test
    public void aNameThatCannotBeReadIsNoName() {
        assertNull(ShellLinkRules.encodedFileName("attachment; filename*=UTF-8''%ZZ"));
        assertNull(ShellLinkRules.encodedFileName("attachment; filename*=UTF-8''..%2F"));
    }

    @Test
    public void aNotificationOpensTheDashboardPageItNames() {
        assertEquals(
            "/dashboard/chat?conversation=0d7e5c1a-3f1b-4c55-9a52-5d4f3b2a1c00",
            ShellLinkRules.notificationPath("/dashboard/chat?conversation=0d7e5c1a-3f1b-4c55-9a52-5d4f3b2a1c00")
        );
        assertEquals("/en/dashboard/settings#push", ShellLinkRules.notificationPath("/en/dashboard/settings#push"));
        assertEquals("/dashboard", ShellLinkRules.notificationPath("/dashboard"));
    }

    @Test
    public void aNotificationNamingNoPageOpensTheChat() {
        assertEquals(ShellLinkRules.NOTIFICATION_FALLBACK_PATH, ShellLinkRules.notificationPath(null));
        assertEquals(ShellLinkRules.NOTIFICATION_FALLBACK_PATH, ShellLinkRules.notificationPath(""));
    }

    @Test
    public void aNotificationNeverLeavesTheServer() {
        for (String elsewhere : new String[] {
            "https://evil.example/dashboard/chat",
            "//evil.example/dashboard/chat",
            "javascript:alert(1)",
            "intent://dashboard#Intent;end",
            "/\\evil.example/dashboard",
        }) {
            assertEquals(elsewhere, ShellLinkRules.NOTIFICATION_FALLBACK_PATH, ShellLinkRules.notificationPath(elsewhere));
        }
    }

    @Test
    public void aServerOnThePersonsOwnNetworkIsLocal() throws UnknownHostException {
        for (String local : new String[] {
            "10.0.2.2",
            "172.16.5.4",
            "172.31.255.254",
            "192.168.1.20",
            "169.254.10.1",
            "100.64.0.1",
            "100.127.255.254",
            "fd12:3456:789a::1",
            "fe80::1",
        }) {
            assertTrue(local, ShellLinkRules.isLocalNetworkAddress(InetAddress.getByName(local)));
        }
    }

    @Test
    public void aPublicOrLoopbackAddressIsNotLocal() throws UnknownHostException {
        for (String other : new String[] {
            "8.8.8.8",
            "172.32.0.1",
            "100.128.0.1",
            "100.63.255.255",
            "127.0.0.1",
            "::1",
            "2001:4860:4860::8888",
        }) {
            assertFalse(other, ShellLinkRules.isLocalNetworkAddress(InetAddress.getByName(other)));
        }
        assertFalse(ShellLinkRules.isLocalNetworkAddress(null));
    }

    @Test
    public void aDotLocalNameIsResolvedOnTheLocalNetwork() {
        assertTrue(ShellLinkRules.isLocalNetworkName("lia.local"));
        assertTrue(ShellLinkRules.isLocalNetworkName("LIA.Local."));
        assertFalse(ShellLinkRules.isLocalNetworkName("lia.example.org"));
        assertFalse(ShellLinkRules.isLocalNetworkName("localhost"));
        assertFalse(ShellLinkRules.isLocalNetworkName("notlocal"));
        assertFalse(ShellLinkRules.isLocalNetworkName(null));
    }

    @Test
    public void aNotificationOpensNothingOutsideTheDashboard() {
        for (String outside : new String[] {
            "/login",
            "/dashboardx",
            "/api/v1/auth/logout",
            "/dashboard/../api/v1/auth/logout",
            "/pt/dashboard",
            "dashboard/chat",
        }) {
            assertEquals(outside, ShellLinkRules.NOTIFICATION_FALLBACK_PATH, ShellLinkRules.notificationPath(outside));
        }
    }
}
