from fastapi import APIRouter

from ..core.config import APP_ENV

router = APIRouter()


@router.get("/health")
def health_check():
    """서버가 동작하는지 확인한다."""
    return {"status": "ok", "service": "ieumnote", "env": APP_ENV}
