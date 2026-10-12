"""로그인 관련 주소가 밖으로 내보내는 모양. DB 모양(models.py)과 따로 정한다."""
from pydantic import BaseModel

class TokenOut(BaseModel):
    """로그인 성공하면 돌려주는 모양 (OAuth2 표준)."""
    access_token: str
    token_type: str

class CounselorOut(BaseModel):
    """상담사를 밖으로 보여 줄 때의 모양. password_hash는 안 보여 줌."""
    id: int
    email: str
    name: str
    role: str
