"""Image proxy route: allowlist, per-IP budget and disk cache in app/imgproxy.py."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app import imgproxy
from app.deps import get_client_factory
from app.http import HttpClientFactory

router = APIRouter()


@router.get("/api/img")
async def proxy_image(request: Request, url: str = Query(..., max_length=2048), client_factory: HttpClientFactory = Depends(get_client_factory)):
    """Proxy a remote image through the backend (allowlist + disk cache in
    app/imgproxy.py), so clients that cannot reach the CDN directly still
    see covers/icons. Non-allowlisted hosts are rejected with 400, and the
    per-IP budget in imgproxy.allow_request keeps the public endpoint from
    being used to hammer upstream hosts."""
    retry_after = imgproxy.allow_request(request.client.host if request.client else "unknown")
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="rate limited",
            headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
        )
    if not imgproxy.host_allowed(url):
        # Errors must never be cached by the browser or an intermediary: only
        # successful proxied bodies carry the immutable cache header.
        raise HTTPException(status_code=400, detail="host not allowed", headers={"Cache-Control": "no-store"})
    try:
        result = await imgproxy.fetch_image(url, client_factory)
    except imgproxy.Throttled:
        # Admission control, not an upstream failure — say so, and tell the
        # client when to retry.
        raise HTTPException(
            status_code=503,
            detail="too many in-flight image fetches",
            headers={"Retry-After": "5", "Cache-Control": "no-store"},
        )
    if result is None:
        # Nothing was cached on this path (e.g. upstream over the size cap),
        # so stale-if-error has nothing to serve — fail loudly but uncached.
        raise HTTPException(status_code=502, detail="upstream fetch failed", headers={"Cache-Control": "no-store"})
    body, content_type = result
    return Response(
        content=body,
        headers={
            "Content-Type": content_type,
            "Cache-Control": "public, max-age=31536000, immutable",
            # imgproxy downgrades non-image content types (incl. SVG) to
            # application/octet-stream. nosniff stops MIME sniffing, but the
            # header that actually prevents markup from rendering/executing
            # on direct navigation is the sandboxed CSP — keep both.
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
