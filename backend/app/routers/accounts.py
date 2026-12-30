"""첫 등록과 상담사 계정 API.

첫 등록은 상담사가 한 명도 없을 때만 열리고, 응답에 복구 코드(DATA_KEY)를 한 번 보여 준다.
"""

import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import profiles
from ..core import pin_guard
from ..core.config import LOGIN_LOCK_MINUTES, PIN_MAX_FAILURES
from ..core.keywrap import stored_for
from ..core.security import hash_password, verify_password
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor
from ..schemas.accounts import (
    CounselorCreateIn,
    CounselorRow,
    MyPasswordIn,
    MyPinIn,
    PasswordIn,
    PinCurrentIn,
    SetupIn,
    SetupOut,
    SetupStateOut,
    pin_problem,
)
from ..services.settings import check_school, save_school, school_values

router = APIRouter()


def require_admin(counselor: Annotated[Counselor, Depends(get_current_counselor)]) -> Counselor:
    if counselor.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="관리자만 할 수 있습니다. 첫 등록한 상담사가 관리자입니다."
        )
    return counselor


def setup_needed(db: Session) -> bool:
    return db.query(Counselor.id).first() is None


@router.get("/setup", response_model=SetupStateOut)
def read_setup(db: Annotated[Session, Depends(get_db)]):
    return {"needed": setup_needed(db), "school": school_values(db)["name"]}


@router.post("/setup", response_model=SetupOut, status_code=status.HTTP_201_CREATED)
def run_setup(body: SetupIn, db: Annotated[Session, Depends(get_db)]):
    """첫 상담사(관리자)와 학교 이름을 등록한다. 이미 상담사가 있으면 409."""
    if not setup_needed(db):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 등록된 상담사가 있습니다. 로그인하세요.")
    # DATA_KEY를 비밀번호로 감싸 저장한다
    counselor = Counselor(
        email=body.email,
        name=body.name,
        role="admin",
        password_hash=hash_password(body.password),
        key_wrap=stored_for(body.password),
    )
    db.add(counselor)
    db.flush()
    values = check_school({**school_values(db), "name": body.school_name})
    save_school(db, values, counselor)
    profiles.rename_current(values["name"])
    db.add(
        AuditLog(
            counselor_id=None,
            action="create_counselor",
            target_type="counselor",
            target_id=counselor.id,
            detail="setup",
        )
    )
    db.commit()
    return {"ok": True, "recovery_code": os.environ.get("DATA_KEY") or None}


@router.get("/counselors", response_model=list[CounselorRow])
def list_counselors(_admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    return db.query(Counselor).order_by(Counselor.id).all()


@router.post("/counselors", response_model=CounselorRow, status_code=status.HTTP_201_CREATED)
def create_counselor(
    body: CounselorCreateIn,
    admin: Annotated[Counselor, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    if db.query(Counselor).filter(Counselor.email == body.email).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 있는 이메일입니다.")
    counselor = Counselor(
        email=body.email,
        name=body.name,
        role=body.role,
        password_hash=hash_password(body.password),
        key_wrap=stored_for(body.password),
    )
    db.add(counselor)
    db.flush()
    db.add(
        AuditLog(
            counselor_id=admin.id,
            action="create_counselor",
            target_type="counselor",
            target_id=counselor.id,
            detail=body.role,
        )
    )
    db.commit()
    db.refresh(counselor)
    return counselor


@router.post("/counselors/{counselor_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    counselor_id: int,
    body: PasswordIn,
    admin: Annotated[Counselor, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    counselor = db.get(Counselor, counselor_id)
    if counselor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담사를 찾을 수 없습니다.")
    counselor.password_hash = hash_password(body.password)
    counselor.key_wrap = stored_for(body.password)  # 비밀번호가 바뀌면 DATA_KEY도 다시 감싼다
    db.add(
        AuditLog(
            counselor_id=admin.id,
            action="reset_password",
            target_type="counselor",
            target_id=counselor.id,
            detail="admin",
        )
    )
    db.commit()


@router.put("/counselors/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(
    body: MyPasswordIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    if not verify_password(body.current, counselor.password_hash):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="지금 비밀번호가 맞지 않습니다.")
    counselor.password_hash = hash_password(body.password)
    counselor.key_wrap = stored_for(body.password)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="reset_password",
            target_type="counselor",
            target_id=counselor.id,
            detail="self",
        )
    )
    db.commit()


def check_pin_owner(counselor: Counselor, current: str) -> None:
    """PIN을 바꾸기 전에 본인인지 확인한다. 지금 PIN이나 계정 비밀번호가 맞아야 한다."""
    key = f"change:{counselor.id}"
    if verify_password(current, counselor.password_hash):
        pin_guard.clear(key)
        return
    if counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="계정 비밀번호가 맞지 않습니다.")
    locked = HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"지금 PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 계정 비밀번호를 넣거나 {LOGIN_LOCK_MINUTES}분 뒤에 다시 하세요.",
    )
    if pin_guard.is_burned(key):
        raise locked
    if not verify_password(current, counselor.pin_hash):
        if pin_guard.record_failure(key, pin_guard.now() + LOGIN_LOCK_MINUTES * 60) >= PIN_MAX_FAILURES:
            raise locked
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="지금 PIN이 맞지 않습니다.")
    pin_guard.clear(key)


@router.put("/counselors/me/pin", status_code=status.HTTP_204_NO_CONTENT)
def set_my_pin(
    body: MyPinIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """잠금 해제 PIN을 정하거나 바꾼다(숫자 4~6자리).

    PIN은 화면을 잠근 브라우저의 잠금 토큰과 함께 써야 하므로 비밀번호를 대신하지 못한다.
    """
    check_pin_owner(counselor, body.current)
    problem = pin_problem(body.pin)
    if problem is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
    counselor.pin_hash = hash_password(body.pin)
    db.add(
        AuditLog(
            counselor_id=counselor.id, action="set_pin", target_type="counselor", target_id=counselor.id, detail="self"
        )
    )
    db.commit()


@router.post("/counselors/me/pin/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_pin(
    body: PinCurrentIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """PIN을 없앤다. 그 뒤로는 비밀번호로만 잠금을 풀 수 있다."""
    if counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="삭제할 PIN이 없습니다.")
    check_pin_owner(counselor, body.current)
    counselor.pin_hash = None
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="remove_pin",
            target_type="counselor",
            target_id=counselor.id,
            detail="self",
        )
    )
    db.commit()
