from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from app.core.settings import settings
from app.core.errors import AppError
from app.core.rate_limiter import visitor_id


def visitor(conn: HTTPConnection) -> str:
    ip = conn.client.host if conn.client else "unknown"
    if settings.trust_proxy and (forwarded := conn.headers.get("x-forwarded-for")):
        ip = forwarded.split(",")[-1].strip()  # the entry our own proxy added
    return visitor_id(ip)


def same_origin(conn: HTTPConnection) -> bool:
    """Browsers always send Origin on WebSockets and cross-site POSTs; other sites must not use ours."""
    origin = conn.headers.get("origin")
    if origin is None:
        return True  # not a browser
    return urlsplit(origin).netloc == conn.headers.get("host") or origin in settings.origins


async def guard(conn: HTTPConnection) -> None:
    if not same_origin(conn):
        raise AppError("forbidden", "This request came from another site.", 403)
    await conn.app.state.limiter.check_request(visitor(conn))


def provider_key(conn: HTTPConnection) -> str:
    key = conn.headers.get("x-provider-key", "").strip()
    if not 10 <= len(key) <= 400 or not key.isascii():
        raise AppError("invalid_key", "Enter your API key.", 401)
    return key
