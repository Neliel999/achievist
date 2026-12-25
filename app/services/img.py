"""Image-proxy service: request budget, allowlist gate and upstream fetch.

The route in app/routers/img.py parses the query string and turns the result
(or a ServiceError) into an HTTP response. The SSRF-relevant policy — host
allowlist, scheme/port rules, redirect checks and the content-type gate —
stays in app/imgproxy.py; this module orchestrates those checks in order and
shapes the success/error headers so the endpoint's behavior is testable
without HTTP.
"""

from app import imgproxy
from app.services import ServiceError


class ImageProxyError(ServiceError):
    """ServiceError carrying the HTTP headers the error response must send."""

    def __init__(self, status_code: int, detail: str, headers: dict[str, str] | None = None):
        super().__init__(status_code, detail)
        # Errors must never be cached by the browser or an intermediary: only
        # successful proxied bodies carry the immutable cache header.
        self.headers = {"Cache-Control": "no-store", **(headers or {})}


async def fetch_proxied_image(url: str, client_ip: str) -> tuple[bytes, dict[str, str]]:
    """Validate, fetch and shape a proxied image response.

    Returns (body, response_headers). Raises ImageProxyError for the request
    budget, disallowed hosts, admission throttling and upstream failures.
    """
    retry_after = imgproxy.allow_request(client_ip)
    if retry_after:
        raise ImageProxyError(429, "rate limited", {"Retry-After": str(retry_after)})
    if not imgproxy.host_allowed(url):
        raise ImageProxyError(400, "host not allowed")
    try:
        result = await imgproxy.fetch_image(url)
    except imgproxy.Throttled:
        # Admission control, not an upstream failure — say so, and tell the
        # client when to retry.
        raise ImageProxyError(
            503, "too many in-flight image fetches", {"Retry-After": "5"}
        )
    if result is None:
        raise ImageProxyError(502, "upstream fetch failed")
    body, content_type = result
    return body, {
        "Content-Type": content_type,
        "Cache-Control": "public, max-age=31536000, immutable",
        # imgproxy downgrades non-image content types (incl. SVG) to
        # application/octet-stream. nosniff stops MIME sniffing, but the
        # header that actually prevents markup from rendering/executing
        # on direct navigation is the sandboxed CSP — keep both.
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
