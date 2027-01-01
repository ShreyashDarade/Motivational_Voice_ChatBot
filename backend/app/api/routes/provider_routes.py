from fastapi import APIRouter, Depends

from app.api.request_guards import guard, provider_key
from app.providers import provider_registry as registry

router = APIRouter()


@router.post("/api/providers/{provider_id}/models", dependencies=[Depends(guard)])
async def models(provider_id: str, key: str = Depends(provider_key)) -> dict:
    """Checks the key and returns what it can use. POST, so no cache or log ever treats it as a page."""
    return (await registry.catalog(provider_id, key)).body()
