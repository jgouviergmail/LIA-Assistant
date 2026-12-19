"""One TLS context for the HTTP/1.1 clients built per call (latency lot, 2026-12-16).

``httpx.AsyncClient()`` builds a new ``ssl.SSLContext`` and loads the whole
certificate bundle into it, every time: measured in the dev container
2026-12-16, 7 ms median and up to 243 ms per client, on the event loop. A
Fish Audio Live direct start reads its 74 tools by id, one client each: about
1.15 s of the worker's loop spent loading the same bundle 74 times, every other
request of the worker waiting behind it. Built once here, a client costs
0.65 ms.

The context is the one ``httpx`` builds for ``verify=True``
(:func:`httpx.create_ssl_context`, the environment's ``SSL_CERT_FILE`` /
``SSL_CERT_DIR`` honoured as there), so verification is unchanged.

HTTP/1.1 ONLY: ``httpcore`` writes the ALPN protocols on the context it is
given at every connection (``["http/1.1"]``, or ``["http/1.1", "h2"]`` for an
``http2=True`` client). Every holder of this context writes the same value; an
HTTP/2 client sharing it would race the others' handshakes — it builds its own
(``test_tls_context.py`` refuses one taking it). Nothing else mutates the
context: no certificate chain is ever loaded into it.
"""

from __future__ import annotations

import functools
import ssl

import httpx

__all__ = ["shared_http1_tls_context"]


@functools.cache
def shared_http1_tls_context() -> ssl.SSLContext:
    """The process's verifying TLS context for HTTP/1.1 clients, built on first use.

    Returns:
        The context to pass as ``verify=`` to an ``httpx`` client that does not
        speak HTTP/2.
    """
    return httpx.create_ssl_context()
