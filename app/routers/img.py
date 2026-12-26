"""Image proxy route: allowlist, per-IP budget and disk cache in app/imgproxy.py."""

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.services import ServiceError
from app.services import img as img_service

router = APIRouter()


@router.get("/api/img")
async def proxy_image(request: Request, url: str = Query(..., max_length=2048)):
    """Proxy a remote image through the backend (allowlist + disk cache in
    app/imgproxy.py), so clients that cannot reach the CDN directly still
    see covers/icons. Non-allowlisted hosts are rejected with 400, and the
    per-IP budget in imgproxy.allow_request keeps the public endpoint from
    being used to hammer upstream hosts."""
    client_ip = request.client.host if request.client else "unknown"
    try:
        body, headers = await img_service.fetch_proxied_image(url, client_ip)
    except ServiceError as e:
        raise HTTPException(
            status_code=e.status_code, detail=e.detail, headers=e.headers
        ) from e
    return Response(content=body, headers=headers)
