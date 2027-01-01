from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.errors import AppError
from app.core.settings import settings

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


@router.get("/readyz")
async def readyz(request: Request, response: Response) -> dict:
    """Whether to send new visitors here. A full instance keeps its calls but takes no more."""
    active = request.app.state.limiter.live_total
    ready = active < settings.live_per_instance
    response.status_code = 200 if ready else 503
    return {"ready": ready, "calls": active, "capacity": settings.live_per_instance}


@router.get("/metrics")
async def prometheus(request: Request) -> Response:
    token = settings.metrics_token
    local = request.client is not None and request.client.host in ("127.0.0.1", "::1") and not settings.trust_proxy
    if not (request.headers.get("authorization") == f"Bearer {token}" if token else local):
        raise AppError("forbidden", "Not available.", 403)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
