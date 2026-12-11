"""첫 등록 · 상담사 계정 (F16, 결정 85) — 다른 상담 도구처럼 '설치하면 브라우저가 열리고 등록부터'.

GET  /setup                      상담사가 하나도 없나(첫 등록 화면을 보일지) — 누구나
POST /setup                      첫 상담사(관리자) + 학교 이름 — 상담사가 없을 때만(있으면 409). 응답에 복구 코드(DATA_KEY)를 한 번 싣는다
GET  /counselors                 계정 목록 — 관리자만
POST /counselors                 계정 더하기 — 관리자만
POST /counselors/{id}/password   비밀번호 바꾸기 — 관리자만
PUT  /counselors/me/password     내 비밀번호 바꾸기 — 지금 비밀번호가 맞아야
PUT  /counselors/me/pin          잠금 해제 PIN 정하기 · 바꾸기(F20-b · F20-c, 결정 96) — 숫자 4~6자리. 처음 정할 때는 계정 비밀번호, 바꿀 때는 지금 PIN(잊었으면 계정 비밀번호)
POST /counselors/me/pin/remove   PIN 없애기 — 지금 PIN(잊었으면 계정 비밀번호). 잠금은 다시 비밀번호로만
비밀번호 원문은 어디에도 남기지 않는다(접속기록엔 누가 · 무엇만). 첫 등록은 상담사가 0명일 때만 열리므로 설치 직후 한 번뿐이다."""
import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor
from ..schemas.accounts import CounselorCreateIn, CounselorRow, MyPasswordIn, MyPinIn, PasswordIn, PinCurrentIn, SetupIn, SetupOut, SetupStateOut, pin_problem
from .. import profiles
from ..core import pin_guard
from ..core.config import LOGIN_LOCK_MINUTES, PIN_MAX_FAILURES
from ..core.keywrap import stored_for
from ..core.security import hash_password, verify_password
from ..services.settings import check_school, save_school, school_values

router = APIRouter()


def require_admin(counselor: Annotated[Counselor, Depends(get_current_counselor)]) -> Counselor:
    if counselor.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="관리자만 할 수 있습니다. 첫 등록한 상담사가 관리자입니다.")
    return counselor


def setup_needed(db: Session) -> bool:
    return db.query(Counselor.id).first() is None


@router.get("/setup", response_model=SetupStateOut)
def read_setup(db: Annotated[Session, Depends(get_db)]):
    return {"needed": setup_needed(db), "school": school_values(db)["name"]}


@router.post("/setup", response_model=SetupOut, status_code=status.HTTP_201_CREATED)
def run_setup(body: SetupIn, db: Annotated[Session, Depends(get_db)]):
    """첫 상담사(관리자)와 학교 이름. 상담사가 이미 있으면 409 — 설치 직후 한 번만 열리는 문."""
    if not setup_needed(db):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 등록된 상담사가 있습니다. 로그인하세요.")
    counselor = Counselor(email=body.email, name=body.name, role="admin", password_hash=hash_password(body.password), key_wrap=stored_for(body.password))   # 열쇠를 비밀번호로 싸 둔다(F16-c)
    db.add(counselor)
    db.flush()
    values = check_school({**school_values(db), "name": body.school_name})
    save_school(db, values, counselor)
    profiles.rename_current(values["name"])   # 이 PC의 학교 목록에 등록한 이름이 보이게(F16-c)
    db.add(AuditLog(counselor_id=None, action="create_counselor", target_type="counselor", target_id=counselor.id, detail="setup"))
    db.commit()
    return {"ok": True, "recovery_code": os.environ.get("DATA_KEY") or None}


@router.get("/counselors", response_model=list[CounselorRow])
def list_counselors(_admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    return db.query(Counselor).order_by(Counselor.id).all()


@router.post("/counselors", response_model=CounselorRow, status_code=status.HTTP_201_CREATED)
def create_counselor(body: CounselorCreateIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    if db.query(Counselor).filter(Counselor.email == body.email).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 있는 이메일입니다.")
    counselor = Counselor(email=body.email, name=body.name, role=body.role, password_hash=hash_password(body.password), key_wrap=stored_for(body.password))
    db.add(counselor)
    db.flush()
    db.add(AuditLog(counselor_id=admin.id, action="create_counselor", target_type="counselor", target_id=counselor.id, detail=body.role))
    db.commit()
    db.refresh(counselor)
    return counselor


@router.post("/counselors/{counselor_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(counselor_id: int, body: PasswordIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    counselor = db.get(Counselor, counselor_id)
    if counselor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담사를 찾을 수 없습니다.")
    counselor.password_hash = hash_password(body.password)
    counselor.key_wrap = stored_for(body.password)   # 열쇠를 새 비밀번호로 다시 싼다(F16-c)
    db.add(AuditLog(counselor_id=admin.id, action="reset_password", target_type="counselor", target_id=counselor.id, detail="admin"))
    db.commit()


@router.put("/counselors/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(body: MyPasswordIn, counselor: Annotated[Counselor, Depends(get_current_counselor)], db: Annotated[Session, Depends(get_db)]):
    if not verify_password(body.current, counselor.password_hash):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="지금 비밀번호가 맞지 않습니다.")
    counselor.password_hash = hash_password(body.password)
    counselor.key_wrap = stored_for(body.password)   # 열쇠를 새 비밀번호로 다시 싼다(F16-c)
    db.add(AuditLog(counselor_id=counselor.id, action="reset_password", target_type="counselor", target_id=counselor.id, detail="self"))
    db.commit()


def check_pin_owner(counselor: Counselor, current: str) -> None:
    """PIN을 정하거나 바꾸거나 없앨 때의 본인 확인 (F20-c, 결정 96): PIN이 있으면 지금 PIN, 없으면(처음 정할 때) 계정 비밀번호.
    PIN을 잊었을 때를 위해 계정 비밀번호는 언제나 받는다. 지금 PIN을 PIN_MAX_FAILURES번 틀리면 LOGIN_LOCK_MINUTES분 동안 계정 비밀번호만 받는다 —
    열어 둔 화면에서 네 자리 숫자를 차례로 넣어 지금 PIN을 알아내지 못하게(core/pin_guard). 처음 정할 때 비밀번호를 묻는 까닭도 같다:
    잠깐 비운 자리에서 남이 제 PIN을 심어 두고 나중에 잠긴 화면을 그 PIN으로 열지 못하게."""
    key = f"change:{counselor.id}"
    if verify_password(current, counselor.password_hash):
        pin_guard.clear(key)
        return
    if counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="계정 비밀번호가 맞지 않습니다.")
    locked = HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                           detail=f"지금 PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 계정 비밀번호를 넣거나 {LOGIN_LOCK_MINUTES}분 뒤에 다시 하세요.")
    if pin_guard.is_burned(key):
        raise locked
    if not verify_password(current, counselor.pin_hash):
        if pin_guard.record_failure(key, pin_guard.now() + LOGIN_LOCK_MINUTES * 60) >= PIN_MAX_FAILURES:
            raise locked
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="지금 PIN이 맞지 않습니다.")
    pin_guard.clear(key)


@router.put("/counselors/me/pin", status_code=status.HTTP_204_NO_CONTENT)
def set_my_pin(body: MyPinIn, counselor: Annotated[Counselor, Depends(get_current_counselor)], db: Annotated[Session, Depends(get_db)]):
    """잠금 해제 PIN 정하기 · 바꾸기 (F20-b · F20-c, 결정 96): 숫자 4~6자리. 본인 확인은 check_pin_owner — 처음엔 계정 비밀번호, 그 뒤로는 지금 PIN.
    PIN 원문은 남기지 않는다(비밀번호와 같은 해시). PIN은 잠근 그 브라우저의 잠금 표와 함께만 통하니(routers/auth.unlock) 비밀번호를 대신하지 않는다."""
    check_pin_owner(counselor, body.current)
    problem = pin_problem(body.pin)
    if problem is not None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
    counselor.pin_hash = hash_password(body.pin)
    db.add(AuditLog(counselor_id=counselor.id, action="set_pin", target_type="counselor", target_id=counselor.id, detail="self"))
    db.commit()


@router.post("/counselors/me/pin/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_pin(body: PinCurrentIn, counselor: Annotated[Counselor, Depends(get_current_counselor)], db: Annotated[Session, Depends(get_db)]):
    """PIN 없애기 — 잠금은 다시 비밀번호로만 풀린다. 지금 PIN(잊었으면 계정 비밀번호)이 맞아야 한다."""
    if counselor.pin_hash is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="삭제할 PIN이 없습니다.")
    check_pin_owner(counselor, body.current)
    counselor.pin_hash = None
    db.add(AuditLog(counselor_id=counselor.id, action="remove_pin", target_type="counselor", target_id=counselor.id, detail="self"))
    db.commit()
