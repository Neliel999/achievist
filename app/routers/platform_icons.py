"""Custom platform icons from PLATFORM_ICONS_DIR (scanning in app/platform_icons.py).

GET /api/platform-icons returns the manifest {etag, icons: {platform: url}}
(scanned once at startup); GET /api/platform-icons/{filename} serves one icon
file with an extension allowlist, explicit Content-Type, nosniff, a size cap
and a containment check inside the icons dir. Both sit behind the session
login like the rest of the API — the files are operator-supplied, not public
CDN bytes like /api/img. The frontend renders them via <img>, so SVG scripts
cannot execute; the sandboxed CSP on the response additionally covers direct
navigation to the file URL.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app import platform_icons
from app.deps import require_user

router = APIRouter()


@router.get("/api/platform-icons")
async def platform_icon_manifest(request: Request, _user: dict = Depends(require_user)):
    state = platform_icons.get_state()
    etag = state["etag"]
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return JSONResponse(
        {
            "etag": etag,
            "icons": {p: platform_icons.icon_url(f) for p, f in sorted(state["icons"].items())},
        },
        headers=headers,
    )


@router.get("/api/platform-icons/{filename}")
async def platform_icon_file(filename: str, request: Request, _user: dict = Depends(require_user)):
    path = platform_icons.resolve_icon_path(filename)
    if path is None:
        # Not a <platform>.<allowed-ext> name, or it escapes the icons dir.
        raise HTTPException(status_code=404, detail="no such platform icon")
    try:
        stat = path.stat()
    except OSError:
        raise HTTPException(status_code=404, detail="no such platform icon")
    if stat.st_size > platform_icons.MAX_ICON_BYTES:
        # Ignored, same as at scan time.
        raise HTTPException(status_code=404, detail="no such platform icon")
    etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
    headers = {
        "Content-Type": platform_icons.content_type_for(path.name),
        "X-Content-Type-Options": "nosniff",
        # Same hardening as /api/img: on direct navigation this stops any
        # markup/script in the file from rendering or executing; served via
        # <img> the CSP does not affect rendering.
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "no-cache",
        "ETag": etag,
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=path.read_bytes(), headers=headers)
