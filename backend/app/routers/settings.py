"""설정 API. 학교 정보와 교시, 나이스 입력값, 직인 그림."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from .. import profiles
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor, SchoolSeal
from ..schemas.settings import MySettingsIn, SchoolSettingsIn, SealUseIn, SettingsOut
from ..services.settings import (
    MAX_SEAL_BYTES,
    MAX_SEAL_KB,
    check_school,
    delete_seal,
    save_school,
    save_seal,
    seal_values,
    settings_out,
)
from .drawings import image_type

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
    """학교 공용 설정을 저장한다."""
    try:
        values = check_school(body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    save_school(db, values, counselor)
    profiles.rename_current(values["name"])
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_settings",
            target_type="settings",
            target_id=None,
            detail="학교 설정",
        )
    )
    db.commit()
    return settings_out(db, counselor)


@router.put("/settings/me", response_model=SettingsOut)
def write_mine(
    body: MySettingsIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 나이스 입력값을 저장한다."""
    counselor.neis_category = body.neis_category
    counselor.neis_affiliation = body.neis_affiliation
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_settings",
            target_type="settings",
            target_id=None,
            detail="내 나이스 값",
        )
    )
    db.commit()
    return settings_out(db, counselor)


@router.put("/settings/seal", response_model=SettingsOut)
def write_seal(
    file: UploadFile,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림을 올린다(PNG, JPG, WEBP, 1MB까지). DB에는 암호화해서 넣는다."""
    data = file.file.read(MAX_SEAL_BYTES + 1)
    if len(data) > MAX_SEAL_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"그림 파일이 큽니다({MAX_SEAL_KB // 1024}MB까지). 직인 부분만 잘라 등록해 주세요.",
        )
    media_type = image_type(data)
    if media_type is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="PNG, JPG, WEBP 그림 파일만 등록할 수 있습니다."
        )
    save_seal(db, data, media_type, counselor)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_settings",
            target_type="settings",
            target_id=None,
            detail=f"직인 그림 등록 {media_type} {max(1, len(data) // 1024)}KB",
        )
    )
    db.commit()
    return settings_out(db, counselor)


@router.get("/settings/seal")
def read_seal(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림. 브라우저에 캐시하지 않는다."""
    seal = db.get(SchoolSeal, 1)
    if seal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="등록한 직인 그림이 없습니다.")
    return Response(content=seal.data, media_type=seal.content_type, headers={"Cache-Control": "no-store"})


@router.delete("/settings/seal", response_model=SettingsOut)
def remove_seal(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림을 지운다. 그 뒤로는 서류에 '(직인)' 글자가 찍힌다."""
    if not delete_seal(db):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="등록한 직인 그림이 없습니다.")
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_settings",
            target_type="settings",
            target_id=None,
            detail="직인 그림 삭제",
        )
    )
    db.commit()
    return settings_out(db, counselor)


@router.post("/settings/seal/uses", status_code=status.HTTP_204_NO_CONTENT)
def use_seal(
    body: SealUseIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인을 넣어 인쇄한 기록을 남긴다. 화면이 인쇄 창을 열기 직전에 부른다.

    인쇄를 취소했는지는 알 수 없어 인쇄 창을 연 것을 기록한다.
    """
    if seal_values(db) is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="등록한 직인 그림이 없습니다.")
    db.add(
        AuditLog(
            counselor_id=counselor.id, action="print_seal", target_type="settings", target_id=None, detail=body.document
        )
    )
    db.commit()
