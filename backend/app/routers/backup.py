"""백업 상태 조회와 지금 백업 API."""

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
    """이 요청이 쓰는 DB 파일의 경로. 테스트에서 DB를 바꿔 끼워도 그 파일을 따라간다."""
    db_file = backups.database_file(db.connection())
    if db_file is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="이 DB는 백업하지 않습니다.")
    return db_file


@router.get("/backup", response_model=BackupStatusOut)
def read_backup_status(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """백업 상태."""
    return backups.status(session_db_file(db))


@router.post("/backup", response_model=BackupStatusOut)
def back_up_now(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """지금 백업한다. 접속기록을 남긴다."""
    db_file = session_db_file(db)
    try:
        backups.run(db_file, "manual", counselor_id=counselor.id, ip=current_client_ip())
    except backups.Busy:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="백업 중입니다. 잠시 뒤 다시 눌러 주세요."
        ) from None
    except backups.BackupError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=error.message) from None
    return backups.status(db_file)
