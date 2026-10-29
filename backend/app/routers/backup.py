"""백업 상태 · 지금 백업 (F5-2a) — 헤더 이름을 누르면 여는 '관리' 창(F5-2b)이 쓴다.
로그인한 상담사 누구나(결정 43 — 상태와 버튼엔 학생 정보가 없다). 복구는 화면에 두지 않는다(서버를 끈 채 명령으로, F5-2c)."""
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core import backups
from ..core.request_context import current_client_ip
from ..database import get_db
from ..deps import get_current_counselor
from ..models import Counselor
from ..schemas.backup import BackupStatusOut

router = APIRouter()


def session_db_file(db: Session) -> Path:
    """이 요청의 DB 파일 — 연결이 실제로 연 파일이라 테스트에서 바꿔 끼운 DB를 그대로 따라간다"""
    db_file = backups.database_file(db.connection())
    if db_file is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="이 DB는 백업하지 않습니다.")
    return db_file


@router.get("/backup", response_model=BackupStatusOut)
def read_backup_status(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """백업 상태 한 줄. 접속기록은 남기지 않는다 — 학생 정보가 없다(알림 확인 폴링과 같은 까닭)."""
    return backups.status(session_db_file(db))


@router.post("/backup", response_model=BackupStatusOut)
def back_up_now(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """지금 백업 — 끝난 상태를 돌려준다(전교생 규모 수십 ms라 '진행 중'을 다시 묻지 않는다). 접속기록 backup 한 줄(누른 상담사 · 접속지)."""
    db_file = session_db_file(db)
    try:
        backups.run(db_file, "manual", counselor_id=counselor.id, ip=current_client_ip())
    except backups.Busy:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="백업 중입니다. 잠시 뒤 다시 눌러 주세요.") from None
    except backups.BackupError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=error.message) from None   # 상담사용 한 줄 — 경로 · 키 · 값 없음
    return backups.status(db_file)
