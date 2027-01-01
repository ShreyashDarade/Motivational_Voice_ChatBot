import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import call_routes, chat_routes, health_routes, provider_routes
from app.core import metrics
from app.core.settings import settings
from app.core.errors import AppError
from app.core.rate_limiter import Limiter
from app.core.log_redaction import setup_logging
from app.providers import provider_transport as transport
from app.services.usage_queue import UsageQueue

setup_logging()
log = logging.getLogger("app")
FRONTEND = Path(__file__).parents[2] / "frontend"

HEADERS = {
    # No inline script and no third party: a stolen key needs a foothold this doesn't give. Inline styles
    # are allowed for the website's components; they can't read or send anything.
    "content-security-policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "permissions-policy": "microphone=(self), camera=(), geolocation=()",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "cache-control": "no-cache",
}


class HeadersAndCounts:
    """Plain ASGI, because response-wrapping middleware would hold back streamed replies."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(message):
            if message["type"] == "http.response.start":
                present = {k for k, _ in message["headers"]}
                message["headers"] += [(k.encode(), v.encode()) for k, v in HEADERS.items() if k.encode() not in present]
                route = getattr(scope.get("route"), "path", "other")
                metrics.http_requests.labels(route, str(message["status"])).inc()
            await send(message)

        await self.app(scope, receive, wrapped)


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis = None
    if settings.redis_url:
        from redis.asyncio import from_url

        redis = from_url(settings.redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1)
    app.state.limiter = Limiter(redis)
    app.state.usage = UsageQueue(redis)
    app.state.usage.start()
    metrics.live_capacity.set(settings.live_per_instance)
    log.info("ready; limits are %s", "shared through redis" if redis else "per instance")
    yield
    await app.state.usage.stop()
    await transport.http.aclose()
    if redis:
        await redis.aclose()


app = FastAPI(title="Motivational Companion", version="2.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(HeadersAndCounts)
for routes in (provider_routes, chat_routes, call_routes, health_routes):
    app.include_router(routes.router)


@app.exception_handler(AppError)
async def app_error(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(exc.body(), exc.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    # The default body echoes the input back; ours never does.
    return JSONResponse(AppError("bad_request", "That request wasn't valid. Reload the page and try again.").body(), 422)


@app.get("/app", include_in_schema=False)
async def app_without_slash() -> RedirectResponse:
    return RedirectResponse("/app/")


# Last, so they never shadow the API. `html=True` serves each folder's index.html.
app.mount("/shared", StaticFiles(directory=FRONTEND / "shared"), name="shared")
app.mount("/app", StaticFiles(directory=FRONTEND / "app", html=True), name="app")
app.mount("/", StaticFiles(directory=FRONTEND / "website", html=True), name="website")
