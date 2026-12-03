"""
URL Validation and SSRF Prevention for Web Fetch Tool.

Multi-tenant security module that prevents:
- SSRF attacks via private/internal IP addresses
- Access to cloud metadata endpoints
- Access to internal services via hostname blacklists
- Non-HTTP(S) schemes
- DNS rebinding attacks: the request connects to the address the check saw
- IPv4-mapped IPv6 bypass attacks

Architecture (ADR-326):
    validate_url() is the single async entry point; its verdict carries the
    addresses it validated, in the resolver's order. pinned_stream() is the ONE
    way a validated URL is requested: connected to a validated address (the
    next one only when a connection cannot be established), the name kept in
    ``Host`` and the SNI, redirects never followed — a redirect is a new URL the caller
    validates and requests again, so every hop is checked BEFORE it is
    contacted. The former shape (validate, then let the client follow
    redirects and re-resolve the name, then check where it ended up) was
    measured to contact a cloud metadata address on a redirect and to hand an
    internal page back under a rebinding name.
    DNS resolution runs via asyncio.to_thread() to avoid blocking the event loop.
    check_ip_safety() is the reusable sync predicate over one address.
"""

import asyncio
import ipaddress
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog

from src.infrastructure.observability.log_facts import url_host
from src.infrastructure.utils.bounded_read import ACCEPT_ENCODING_HEADER
from src.infrastructure.utils.http_cookies import drop_unsendable_cookies
from src.infrastructure.utils.pinned_transport import PINNED_ADDRESS_EXTENSION, PinnedAsyncClient

logger = structlog.get_logger(__name__)

# ============================================================================
# BLOCKED NETWORK RANGES
# RFC 1918 + RFC 6598 + loopback + link-local + metadata + ULA + reserved
# ============================================================================

_BLOCKED_IP_NETWORKS = [
    # IPv4 private (RFC 1918)
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    # IPv4 loopback
    ipaddress.ip_network("127.0.0.0/8"),
    # IPv4 link-local + AWS/GCP metadata
    ipaddress.ip_network("169.254.0.0/16"),
    # IPv4 "this" network
    ipaddress.ip_network("0.0.0.0/8"),
    # IPv4 CGNAT / Shared Address Space (RFC 6598)
    ipaddress.ip_network("100.64.0.0/10"),
    # IPv4 benchmarking (RFC 2544)
    ipaddress.ip_network("198.18.0.0/15"),
    # IPv4 documentation / test-nets (RFC 5737)
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    # IPv4 reserved for future use
    ipaddress.ip_network("240.0.0.0/4"),
    # IPv4 multicast
    ipaddress.ip_network("224.0.0.0/4"),
    # IPv6 loopback
    ipaddress.ip_network("::1/128"),
    # IPv6 ULA (Unique Local Address)
    ipaddress.ip_network("fc00::/7"),
    # IPv6 link-local
    ipaddress.ip_network("fe80::/10"),
]

# ============================================================================
# BLOCKED HOSTNAMES (case-insensitive)
# ============================================================================

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "metadata.google",
        "169.254.169.254",  # AWS/GCP metadata endpoint
    }
)

_BLOCKED_HOSTNAME_SUFFIXES = (
    ".internal",
    ".local",
    ".localhost",
)

# ============================================================================
# ALLOWED SCHEMES
# ============================================================================

_ALLOWED_SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class UrlValidationResult:
    """Immutable result of URL validation.

    ``resolved_ips`` are the addresses the verdict validated — the raw IP of
    the URL, or what the name resolved to at check time. A request made on the
    verdict connects to ONE of them (:func:`pinned_stream`), never to a fresh
    resolution of the name: a name that answers a public address at check
    time and a private one at connect time (DNS rebinding) was measured to hand
    an internal page back to the tool (ADR-326). A valid verdict always carries
    at least one; a refusal carries none.
    """

    valid: bool
    url: str
    error: str | None = None
    https_upgraded: bool = False
    resolved_ips: tuple[str, ...] = ()


def _normalize_ip(
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """
    Normalize IP address, extracting IPv4 from IPv4-mapped IPv6 addresses.

    Prevents bypass via ::ffff:127.0.0.1 (IPv4-mapped IPv6) which would
    otherwise evade IPv4 blocklist checks.
    """
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def check_ip_safety(ip_str: str) -> bool:
    """
    Check if an IP address is safe (not in blocked ranges).

    Reusable helper for both pre-fetch DNS validation and post-redirect checks.
    Handles IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1 → 127.0.0.1).

    Args:
        ip_str: IP address string (IPv4 or IPv6)

    Returns:
        True if the IP is safe (public), False if blocked (private/internal)
    """
    try:
        addr = _normalize_ip(ipaddress.ip_address(ip_str))
    except ValueError:
        return False

    return not any(addr in network for network in _BLOCKED_IP_NETWORKS)


def _check_hostname_safety(hostname: str) -> str | None:
    """
    Check hostname against blacklists.

    Returns None if safe, error message if blocked.
    """
    hostname_lower = hostname.lower()

    if hostname_lower in _BLOCKED_HOSTNAMES:
        return f"Blocked hostname: {hostname}"

    if any(hostname_lower.endswith(suffix) for suffix in _BLOCKED_HOSTNAME_SUFFIXES):
        return f"Blocked hostname suffix: {hostname}"

    return None


def _resolve_dns_sync(hostname: str) -> list[str]:
    """
    Resolve hostname to IP addresses (synchronous, run via asyncio.to_thread).

    Returns list of resolved IP strings.
    Raises socket.gaierror on DNS failure — including a hostname no IDNA
    encoder accepts (a label past 63 characters), which getaddrinfo reports
    as a UnicodeError before asking any resolver: the callers' contract is
    a verdict, never an exception.
    """
    try:
        results = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except UnicodeError as exc:
        raise socket.gaierror(socket.EAI_NONAME, "hostname cannot be encoded") from exc
    # sockaddr[0] is typed str | int (typeshed widens for non-IP families); for
    # AF_INET/AF_INET6 it is always the IP string — keep only those. The ORDER is
    # part of the answer: the resolver sorts it (RFC 6724), a family this host
    # cannot route last. A set threw it away, so the pinned address followed the
    # worker's hash seed — measured on production (no IPv6 route): an IPv6
    # address pinned first failed every fetch of that host (ADR-326, 2026-10-13).
    ordered: dict[str, None] = {}
    for result in results:
        host = result[4][0]
        if isinstance(host, str):
            ordered.setdefault(host, None)
    return list(ordered)


def literal_refusal(url: str) -> str | None:
    """Why a URL is refused before its name is resolved, or ``None``.

    The checks :func:`validate_url` makes before any DNS: a URL at all, an
    HTTP(S) scheme, a hostname, a name off the blacklists, a literal address
    off the blocked ranges. For a caller that must refuse a URL where no
    network call may run — an API boundary (ADR-387). Passing it proves
    nothing about where the name resolves: the fetch validates every hop.

    Args:
        url: Raw URL from a person or a model.

    Returns:
        The refusal, worded as :func:`validate_url` words it; ``None`` when
        only resolving the name can tell.
    """
    if not url or not url.strip():
        return "Empty URL"
    try:
        parsed = urlparse(url.strip())
        hostname = parsed.hostname
    except Exception:
        return "Malformed URL"
    scheme = (parsed.scheme or "").lower()
    if scheme not in _ALLOWED_SCHEMES:
        return f"Unsupported scheme: {scheme or 'none'}. Only HTTP/HTTPS allowed"
    if not hostname:
        return "No hostname in URL"
    hostname_error = _check_hostname_safety(hostname)
    if hostname_error:
        return hostname_error
    try:
        ip_addr = ipaddress.ip_address(hostname)
    except ValueError:
        return None  # A name: judged once resolved.
    if not check_ip_safety(str(ip_addr)):
        return f"Blocked IP address: {hostname}"
    return None


async def validate_url(
    url: str, *, dns_resolver: Callable[[str], list[str]] | None = None
) -> UrlValidationResult:
    """
    Validate a URL for safety (SSRF prevention) and normalize it.

    Steps:
        1. What the URL's spelling rules out (:func:`literal_refusal`): the
           scheme (HTTP/HTTPS only), the hostname, its blacklists, a literal
           address in a blocked range
        2. Resolve DNS (async, non-blocking) and check IPs against blocked ranges
        3. Upgrade HTTP to HTTPS

    Args:
        url: Raw URL from user/LLM

    Returns:
        UrlValidationResult with valid=True and sanitized URL, or valid=False with error
    """
    if not url or not url.strip():
        return UrlValidationResult(valid=False, url="", error="Empty URL")

    url = url.strip()

    # 1. What the spelling alone rules out — the one implementation.
    refusal = literal_refusal(url)
    if refusal is not None:
        return UrlValidationResult(valid=False, url=url, error=refusal)
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname
    if not hostname:  # pragma: no cover — literal_refusal refused it already
        return UrlValidationResult(valid=False, url=url, error="No hostname in URL")

    # A raw IP is its own (already checked) address: no DNS to ask.
    try:
        ip_addr = ipaddress.ip_address(hostname)
        resolved_ips = [str(ip_addr)]
    except ValueError:
        # Not a raw IP — resolve DNS
        try:
            resolved_ips = await asyncio.to_thread(dns_resolver or _resolve_dns_sync, hostname)
        except socket.gaierror:
            return UrlValidationResult(
                valid=False,
                url=url,
                error=f"DNS resolution failed for: {hostname}",
            )

        # 2. Check resolved IPs against blocked ranges
        for ip_str in resolved_ips:
            if not check_ip_safety(ip_str):
                logger.warning(
                    "ssrf_blocked_dns",
                    hostname=hostname,
                    resolved_ip=ip_str,
                )
                return UrlValidationResult(
                    valid=False,
                    url=url,
                    error=f"Hostname {hostname} resolves to blocked IP: {ip_str}",
                )

    # 3. Upgrade HTTP → HTTPS
    https_upgraded = False
    safe_url = url
    if scheme == "http":
        safe_url = "https" + url[4:]
        https_upgraded = True

    return UrlValidationResult(
        valid=True,
        url=safe_url,
        https_upgraded=https_upgraded,
        resolved_ips=tuple(resolved_ips),
    )


def pinned_request_parts(
    verdict: UrlValidationResult,
    address: str | None = None,
) -> tuple[httpx.URL, dict[str, str], dict[str, Any]]:
    """What a request made on a verdict is built from: its URL, headers, extensions.

    The URL's host is an address the verdict VALIDATED — ``address``, or the
    first in the resolver's order — so the connection goes where the check
    looked; the ``Host`` header and, over TLS, the SNI
    carry the name, so the server answers for the right site and the
    certificate is verified against the name, never the address. The name is
    the WIRE form (``raw_host``, IDNA-encoded): a header is ASCII, and
    ``URL.host`` of an internationalised name is its decoded spelling — sent as
    a header it raised ``UnicodeEncodeError`` where the plain URL, encoded by
    the client itself, had always worked. :func:`pinned_stream` keeps these two
    headers OVER a caller's own.

    Args:
        verdict: A VALID verdict of :func:`validate_url`.
        address: One of the verdict's validated addresses; its first when None.

    Returns:
        ``(url, headers, extensions)`` for ``client.build_request``.

    Raises:
        ValueError: The verdict is a refusal, validated no address, or did not
            validate ``address``.
    """
    if not verdict.valid or not verdict.resolved_ips:
        raise ValueError("a request is made on a valid verdict that carries an address")
    target = verdict.resolved_ips[0] if address is None else address
    if target not in verdict.resolved_ips:
        raise ValueError("a request is pinned on an address its verdict validated")
    logical = httpx.URL(verdict.url)
    pinned = logical.copy_with(host=target)
    wire_name = logical.raw_host.decode("ascii")
    headers = {"Host": logical.netloc.decode("ascii")}
    extensions: dict[str, Any] = {}
    if logical.scheme == "https":
        extensions["sni_hostname"] = wire_name
    return pinned, headers, extensions


@asynccontextmanager
async def pinned_stream(
    client: PinnedAsyncClient,
    method: str,
    verdict: UrlValidationResult,
    *,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    timeout: float | httpx.Timeout | None = None,
) -> AsyncIterator[httpx.Response]:
    """Open a streaming request on a verdict, connected to an address it validated.

    The ONE way a validated URL is requested (ADR-326): redirects are never
    followed here — a redirect is a new URL, which the caller validates and
    requests through this function again, so every hop is checked BEFORE it is
    contacted and connects to an address that was checked.

    The validated addresses are tried in the resolver's order, the next one
    only when the connection to the previous could not be ESTABLISHED
    (``httpx.ConnectError``: refused, unreachable, TLS handshake) — nothing was
    sent, and every candidate passed the check, so the SSRF guarantee holds.
    Nothing else moves on: not a timeout (it already spent the request's
    budget), not an answer (an error status included), not an exception the
    caller's own block raises.

    A cookie an earlier hop set and no header can carry is dropped from the
    client's jar first (:func:`drop_unsendable_cookies`): kept, it made every
    later request of the client fail to build.

    Args:
        client: The caller's client — a :class:`PinnedAsyncClient`, the only
            one whose transport connects to the address it is handed. Typed so,
            MyPy refuses any other at every caller; the check below stays for
            an untyped one. Annotated ``httpx.AsyncClient`` when v6.0.0 moved
            the pinning into that transport, it let the page watch keep its
            plain client: every watched page failed on the check, read as « the
            source did not answer » (ADR-326 amendment 2026-11-30).
        method: The HTTP method.
        verdict: A valid verdict of :func:`validate_url`.
        headers: The caller's headers. The pinning ``Host`` wins over any
            ``host`` they carry, whatever its case: a request that could be
            unpinned by a header would not be pinned. Without an
            ``Accept-Encoding`` of theirs, the request offers exactly the
            codings ``read_bounded`` decodes under its ceiling — never the
            client's default, which grows with whatever decoder is installed.
        content: The request's body, when it carries one.
        timeout: The request timeout, the client's when None.

    Yields:
        The streamed response, closed when the block exits.

    Raises:
        ValueError: The verdict is a refusal, or validated no address.
        TypeError: An untyped caller handed another client.
        httpx.ConnectError: No validated address accepted a connection (the
            last refusal).
    """
    if not verdict.valid or not verdict.resolved_ips:
        raise ValueError("a request is made on a valid verdict that carries an address")
    if not isinstance(client, PinnedAsyncClient):
        raise TypeError("A checked URL requires PinnedAsyncClient")
    drop_unsendable_cookies(client.cookies, verdict.url)
    caller_headers = {k: v for k, v in (headers or {}).items() if k.lower() != "host"}
    if not any(name.lower() == "accept-encoding" for name in caller_headers):
        caller_headers["Accept-Encoding"] = ACCEPT_ENCODING_HEADER
    timeout_kwargs: dict[str, Any] = {} if timeout is None else {"timeout": timeout}
    refusals: list[httpx.ConnectError] = []
    for attempt, address in enumerate(verdict.resolved_ips, start=1):
        url, pin_headers, extensions = pinned_request_parts(verdict, address=address)
        extensions[PINNED_ADDRESS_EXTENSION] = address
        request = client.build_request(
            method,
            verdict.url,
            headers={**caller_headers, **pin_headers},
            content=content,
            extensions=extensions,
            **timeout_kwargs,
        )
        try:
            response = await client.send(request, stream=True, follow_redirects=False)
        except httpx.ConnectError as refusal:
            refusals.append(refusal)
            logger.info(
                "pinned_fetch_address_unreachable",
                url_host=url_host(verdict.url),
                address_family="ipv6" if ":" in address else "ipv4",
                attempt=attempt,
                addresses=len(verdict.resolved_ips),
            )
            continue
        try:
            yield response
        finally:
            await response.aclose()
        return
    # Every validated address refused the connection: the last refusal speaks.
    raise refusals[-1]
