from urllib.parse import urlparse

from flask import has_request_context, request


def dev_request_hostname() -> str:
    """
    Return the hostname the browser used to reach the local dev server so
    links and emulator URLs pointing at sibling local services (Firebase Auth
    emulator, Vite PWA dev server, GAE admin blobstore) work both on
    localhost and when accessing the dev server over a LAN.

    Falls back to ``"localhost"`` outside a Flask request context (e.g.
    deferred tasks, cron jobs, or unit tests). IPv6 literals are bracketed so
    callers can safely format ``f"{host}:{port}"``.
    """
    if not has_request_context():
        return "localhost"

    try:
        hostname = urlparse(request.host_url).hostname or "localhost"
    except ValueError:
        return "localhost"

    if ":" in hostname:
        return f"[{hostname}]"
    return hostname
