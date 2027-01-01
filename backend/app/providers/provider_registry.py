"""Provider lookup and the short-lived model cache."""
import hashlib
import hmac
import secrets
import time

from app.core.settings import settings
from app.core.errors import AppError
from app.providers.provider_contract import Catalog, Provider
from app.providers.gemini_provider import Gemini
from app.providers.openai_provider import OpenAI

PROVIDERS: dict[str, Provider] = {p.id: p for p in (Gemini(), OpenAI())}
_SALT = secrets.token_bytes(32)  # new on every start, so cache entries can't be traced to a key
_cache: dict[bytes, tuple[float, Catalog]] = {}


def provider(provider_id: str) -> Provider:
    try:
        return PROVIDERS[provider_id]
    except KeyError:
        raise AppError("bad_request", "Choose Gemini or OpenAI.", 404) from None


async def catalog(provider_id: str, key: str) -> Catalog:
    source = provider(provider_id)
    slot = hmac.new(_SALT, f"{provider_id}:{key}".encode(), hashlib.sha256).digest()
    now = time.monotonic()
    for old in [k for k, (expires, _) in _cache.items() if expires < now]:
        del _cache[old]
    if slot not in _cache:
        _cache[slot] = (now + settings.model_cache_s, await source.catalog(key))
    return _cache[slot][1]
