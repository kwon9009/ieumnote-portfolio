from fastapi import APIRouter

router = APIRouter()

@router.get("/health")
def health_check():
    """서버가 살아 있는지 확인하는 가장 단순한 엔드포인트."""
    return {"status": "ok", "service": "ieumnote"}
