"""학교 설정 (F14-a, 결정 78) — '관리' 창의 '학교 설정' 화면이 쓴다.

GET /settings            학교 공용 설정 + 내 나이스 값 + 보기
PUT /settings/school     학교 공용 설정 저장(이름 · Wee 설치 구분 · 2학기 시작일 · 교시) — 접속기록 edit_settings
PUT /settings/me         내 나이스 값 저장(상담분류 · 상담사소속) — 접속기록 edit_settings
PUT /settings/seal       직인 그림을 올리거나 바꾼다(F25-q, 결정 157). 접속기록 edit_settings
GET /settings/seal       직인 그림 바이트(설정 화면의 미리 보기와 서류의 '학교장' 자리)
DELETE /settings/seal    직인 그림을 지운다. 접속기록 edit_settings
POST /settings/seal/uses 직인 그림을 넣어 인쇄한다는 기록. 접속기록 print_seal(덧붙임에 서류 이름)

로그인한 상담사 누구나(문서 양식과 같이 학교 공용 — 결정 77). 학생 정보가 없어 읽기엔 접속기록을 남기지 않는다.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor, SchoolSeal
from ..schemas.settings import MySettingsIn, SchoolSettingsIn, SealUseIn, SettingsOut
from .. import profiles
from ..services.settings import MAX_SEAL_BYTES, MAX_SEAL_KB, check_school, delete_seal, save_school, save_seal, seal_values, settings_out
from .drawings import image_type   # 파일 머리로 그림 종류를 본다(JPEG, PNG, WEBP). 그림검사 그림과 같은 규칙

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


# ----- 직인 그림 (F25-q, 결정 157) -----
# 서류 맺음 부분의 '학교장 (직인)' 자리에 넣어 인쇄할 그림. 학교 공용 한 장이고 로그인한 상담사 누구나 다룬다(학교 설정과 같다).
# 근거: 「국립 각급 학교 관인규칙」 제7조(전자이미지관인은 대장에 등록한 것만 쓴다), 제10조(인영을 인쇄해 쓰려면 기관장의 승인, 사용 명세는 관리대장에).
# 대전의 공립학교는 「대전광역시교육감 소관 공인 조례」 제9조가 이 규칙을 적용한다. 승인과 대장은 학교의 일이고, 프로그램은 넣어 인쇄한 일을 접속기록에 남긴다.
@router.put("/settings/seal", response_model=SettingsOut)
def write_seal(
    file: UploadFile,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림을 올린다(PNG, JPG, WEBP, 1MB까지). 이미 있으면 바꿔 넣는다. 접속기록 edit_settings"""
    data = file.file.read(MAX_SEAL_BYTES + 1)
    if len(data) > MAX_SEAL_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=f"그림 파일이 큽니다({MAX_SEAL_KB // 1024}MB까지). 직인 부분만 잘라 올려 주세요.")
    media_type = image_type(data)
    if media_type is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="PNG, JPG, WEBP 그림 파일만 올릴 수 있습니다.")
    save_seal(db, data, media_type, counselor)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_settings", target_type="settings", target_id=None, detail=f"직인 그림 등록 {media_type} {max(1, len(data) // 1024)}KB"))
    db.commit()
    return settings_out(db, counselor)


@router.get("/settings/seal")
def read_seal(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림 바이트. 평문은 응답에만 있고 표에는 암호문뿐이다. 브라우저 캐시에 남기지 않는다.
    읽기에는 접속기록을 남기지 않는다(학생 정보가 아니고 화면을 열 때마다 읽는다). 기록은 넣어 인쇄할 때 남긴다"""
    seal = db.get(SchoolSeal, 1)
    if seal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="올려 둔 직인 그림이 없습니다.")
    return Response(content=seal.data, media_type=seal.content_type, headers={"Cache-Control": "no-store"})


@router.delete("/settings/seal", response_model=SettingsOut)
def remove_seal(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림을 지운다. 지운 뒤의 서류에는 전처럼 '(직인)' 글자가 찍힌다. 접속기록 edit_settings"""
    if not delete_seal(db):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="올려 둔 직인 그림이 없습니다.")
    db.add(AuditLog(counselor_id=counselor.id, action="edit_settings", target_type="settings", target_id=None, detail="직인 그림 삭제"))
    db.commit()
    return settings_out(db, counselor)


@router.post("/settings/seal/uses", status_code=status.HTTP_204_NO_CONTENT)
def use_seal(
    body: SealUseIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직인 그림을 넣어 인쇄한다는 기록 한 줄. 화면이 인쇄 창을 열기 직전에 부르고, 이 기록이 남은 뒤에만 직인을 종이에 찍는다.
    접속기록 print_seal: 누가, 언제, 어느 서류에(덧붙임에 서류 이름). 인쇄 창에서 취소했는지는 프로그램이 알 수 없어, 창을 연 일을 기록한다"""
    if seal_values(db) is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="올려 둔 직인 그림이 없습니다.")
    db.add(AuditLog(counselor_id=counselor.id, action="print_seal", target_type="settings", target_id=None, detail=body.document))
    db.commit()
