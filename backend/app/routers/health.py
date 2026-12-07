from fastapi import APIRouter

from ..core.config import APP_ENV

router = APIRouter()

@router.get("/health")
def health_check():
    """서버가 살아 있는지 확인하는 가장 단순한 엔드포인트."""
    return {"status": "ok", "service": "ieumnote", "env": APP_ENV}  # env: 화면이 시연 서버(demo)에서 "베타 테스트" 표시를 띄운다
