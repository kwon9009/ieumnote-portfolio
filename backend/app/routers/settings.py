"""학교 설정 (F14-a, 결정 78) — '관리' 창의 '학교 설정' 화면이 쓴다.

GET /settings            학교 공용 설정 + 내 나이스 값 + 보기
PUT /settings/school     학교 공용 설정 저장(이름 · Wee 설치 구분 · 2학기 시작일 · 교시) — 접속기록 edit_settings
PUT /settings/me         내 나이스 값 저장(상담분류 · 상담사소속) — 접속기록 edit_settings

로그인한 상담사 누구나(문서 양식과 같이 학교 공용 — 결정 77). 학생 정보가 없어 읽기엔 접속기록을 남기지 않는다.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor
from ..schemas.settings import MySettingsIn, SchoolSettingsIn, SettingsOut
from .. import profiles
from ..services.settings import check_school, save_school, settings_out

router = APIRouter()


@router.get("/settings", response_model=SettingsOut)
def read_settings(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    return settings_out(db, counselor)


@router.put("/settings/school", response_model=SettingsOut)
def write_school(
    body: SchoolSettingsIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학교 공용 한 줄 — 뜻이 틀리면 422(문장 그대로 화면에). 접속기록 edit_settings"""
    try:
        values = check_school(body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    save_school(db, values, counselor)
    profiles.rename_current(values["name"])   # 이 PC의 학교 목록(설치형)에도 같은 이름(F16-c)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_settings", target_type="settings", target_id=None, detail="학교 설정"))
    db.commit()
    return settings_out(db, counselor)


@router.put("/settings/me", response_model=SettingsOut)
def write_mine(
    body: MySettingsIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 나이스 값 — 내 파일에만 들어간다. 접속기록 edit_settings"""
    counselor.neis_category = body.neis_category
    counselor.neis_affiliation = body.neis_affiliation
    db.add(AuditLog(counselor_id=counselor.id, action="edit_settings", target_type="settings", target_id=None, detail="내 나이스 값"))
    db.commit()
    return settings_out(db, counselor)
