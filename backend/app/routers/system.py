"""이 PC의 이음노트 (F16-b, 결정 85) — 실행기 없이 학교 설정 화면에서: 학교 목록 · 새 학교 · 이 학교로 바꾸기 · 학교 가져오기 · 복구 코드 · 교내망 · 모델 받기 · AI 도우미 설치.

GET  /system/backups               백업 폴더(USB) · 꽂힌 USB · 자동 백업 목록 — 관리자(F16-c)
POST /system/backup/folder         백업 폴더를 USB로(또는 기본으로) → 다시 켠다 — 관리자
GET  /system/backup/export         지금 백업해서 파일로 내려받기(USB에 두고 다른 PC에서 복원) — 관리자
POST /system/backup/open           백업 폴더를 탐색기로 — 관리자
POST /system/restore               백업 파일 + 이메일 + 비밀번호 → 새 학교(머리의 싼 열쇠를 비밀번호로 푼다). 설치 직후(상담사 없음)면 로그인 없이 받고 바로 그 학교로 다시 켠다 — 아니면 관리자
GET  /system/state                 상태(설치형인지 · 지금 학교 · 교내망 주소 · 음성 인식 · AI 도우미 · 진행 중 작업) — 로그인한 누구나(화면이 2초마다 본다)
GET  /system/schools               이 PC의 학교 목록 — 관리자
POST /system/schools               새 학교(폴더 · 비밀키 · 표) — 관리자
POST /system/switch                이 학교로 바꾸기 → current.json + 서버가 잠시 뒤 꺼지고 부팅 파일이 다시 켠다(화면은 스스로 새로고침) — 관리자
POST /system/import                학교 가져오기(이름 · 복구 코드 · 옮겨 온 ieumnote.db 올리기) — 관리자
POST /system/recovery              복구 코드 보기 — 관리자가 제 비밀번호를 다시 넣어야(자리를 비운 PC에서 열리지 않게)
POST /system/lan                   교내망에서 열기 켜기 · 끄기 → 다시 켤 때 적용(바로 다시 켠다) — 관리자
POST /system/stt/download          음성 인식 모델 받기(뒤에서) — 관리자
POST /system/ai/install            AI 도우미 설치(Ollama 설치 파일 받기 · 서명 확인 · 조용히 설치 · 모델 받기) — 관리자
학교 칸(목록 · 바꾸기 · 가져오기 · 복구 코드 · 교내망)은 설치형(IEUMNOTE_PROFILE이 있는 서버)에서만 — 개발 · 시연 서버는 409."""
import base64
import os
import secrets
import shutil
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .. import profiles
from ..core import backup_format, backups, crypto, keywrap
from ..core.security import verify_password
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor
from ..schemas.system import BackupFolderIn, BackupFolderOut, BackupsOut, ImportOut, LanIn, LanOut, RecoveryIn, RecoveryOut, RestoreOut, SchoolIn, SchoolRow, StartedOut, SttIn, SwitchIn, SwitchOut, SystemState
from ..services import installer
from .accounts import require_admin, setup_needed

router = APIRouter()


def my_profile() -> profiles.Profile:
    profile = profiles.current_profile()
    if profile is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="설치형(상담사 PC)에서만 할 수 있습니다.")
    return profile


def note(db: Session, counselor: Counselor, action: str, detail: str) -> None:
    db.add(AuditLog(counselor_id=counselor.id, action=action, target_type="system", target_id=None, detail=detail[:200]))
    db.commit()


def rows() -> list[SchoolRow]:
    current = profiles.read_current()
    return [SchoolRow(slug=p.slug, name=p.name, created_at=p.created_at, current=p.slug == current) for p in profiles.list_profiles()]


@router.get("/system/state", response_model=SystemState)
def read_state(_counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    profile = profiles.current_profile()
    school = None
    lan_url = None
    if profile is not None:
        school = {"slug": profile.slug, "name": profile.name, "lan": profile.lan, "port": profile.port}
        if profile.lan:
            ip = profiles.lan_ip()
            lan_url = f"http://{ip}:{profile.port}/go" if ip else None
    return {"installed": profile is not None, "school": school, "lan_url": lan_url, "stt": installer.stt_state(), "ai": installer.ai_state()}


@router.get("/system/schools", response_model=list[SchoolRow])
def list_schools(_admin: Annotated[Counselor, Depends(require_admin)]):
    my_profile()
    return rows()


@router.post("/system/schools", response_model=SchoolRow, status_code=status.HTTP_201_CREATED)
def create_school(body: SchoolIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    my_profile()
    try:
        made = profiles.create_profile(body.name)
    except Exception as error:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)[:300]) from None
    note(db, admin, "school_create", made.slug)
    return SchoolRow(slug=made.slug, name=made.name, created_at=made.created_at, current=False)


@router.post("/system/switch", response_model=SwitchOut, status_code=status.HTTP_202_ACCEPTED)
def switch_school(body: SwitchIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    my_profile()
    target = profiles.find_profile(body.slug)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="그 학교가 이 PC에 없습니다.")
    note(db, admin, "school_switch", target.slug)
    profiles.request_restart(target.slug)
    return {"restarting": True, "slug": target.slug, "name": target.name}


@router.post("/system/import", response_model=ImportOut, status_code=status.HTTP_201_CREATED)
def import_school(admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)],
                  name: Annotated[str, Form(min_length=1, max_length=60)], code: Annotated[str, Form(min_length=1, max_length=60)], file: Annotated[UploadFile, File()]):
    my_profile()
    staging = profiles.downloads_dir() / "import"
    staging.mkdir(parents=True, exist_ok=True)
    moved = staging / "ieumnote.db"
    try:
        with open(moved, "wb") as out:
            shutil.copyfileobj(file.file, out)
        if moved.stat().st_size < 1024 or moved.read_bytes()[:16] != b"SQLite format 3\x00":
            raise ValueError("ieumnote.db 파일이 아닙니다. 옛 PC의 학교 폴더에서 ieumnote.db를 고르세요.")
        try:
            made = profiles.import_profile(name, code, moved)
        except (ValueError, RuntimeError) as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)[:300]) from None
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)   # 올린 사본은 남기지 않는다(프로필 폴더에 복사됐다)
    note(db, admin, "school_import", made.slug + (" verified" if made.verified else " unverified"))
    return {"slug": made.slug, "name": made.name, "verified": made.verified}


@router.post("/system/recovery", response_model=RecoveryOut)
def show_recovery(body: RecoveryIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    profile = my_profile()
    if not verify_password(body.password, admin.password_hash):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="비밀번호가 맞지 않습니다.")
    note(db, admin, "recovery_code", profile.slug)
    return {"code": profiles.recovery_code(profile)}


@router.post("/system/lan", response_model=LanOut, status_code=status.HTTP_202_ACCEPTED)
def set_lan(body: LanIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    profile = my_profile()
    if profile.lan == body.on:
        return {"on": profile.lan, "restarting": False}
    profile.lan = body.on
    profile.save()
    note(db, admin, "lan_" + ("on" if body.on else "off"), profile.slug)
    profiles.request_restart(profile.slug)
    return {"on": body.on, "restarting": True}


@router.post("/system/stt/download", response_model=StartedOut, status_code=status.HTTP_202_ACCEPTED)
def download_stt(body: SttIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    name = body.model or installer.STT_MODEL
    if name not in installer.STT_REPOS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="받을 수 있는 모델이 아닙니다(turbo · small · medium).")
    started = installer.start_stt_download(name)
    if started:
        note(db, admin, "stt_download", name)
    return {"started": started}


@router.post("/system/ai/install", response_model=StartedOut, status_code=status.HTTP_202_ACCEPTED)
def install_ai(admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    started = installer.start_ai_install()
    if started:
        note(db, admin, "ai_install", installer.LLM_MODEL)
    return {"started": started}


# ── 백업 · 복원 (F16-c, 결정 86) ──
optional_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
IS_WINDOWS = os.name == "nt"


def my_db_file(db: Session) -> Path:
    found = backups.database_file(db.connection())
    if found is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="파일 DB가 아닙니다.")
    return found


def _raw_key(key: str) -> bytes:
    return base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))


@router.get("/system/backups", response_model=BackupsOut)
def list_backups(_admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    profile = my_profile()
    db_file = my_db_file(db)
    folder = backups.folder_for(db_file)
    try:
        files = backups.listing(folder, db_file.stem)
    except backups.BackupError:
        files = []
    rows_out = []
    for item in files:
        try:
            size = item.path.stat().st_size
        except OSError:
            size = 0
        rows_out.append({"name": item.path.name, "at": item.at.isoformat(timespec="seconds"), "kind": backups.KIND_LABEL.get(item.made_by, item.kind), "size": size})
    return {"folder": str(folder), "default": not profile.backup_dir, "drives": profiles.removable_drives(), "files": rows_out}


@router.post("/system/backup/folder", response_model=BackupFolderOut, status_code=status.HTTP_202_ACCEPTED)
def set_backup_folder(body: BackupFolderIn, admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    profile = my_profile()
    if body.drive:
        if body.drive not in {row["drive"] for row in profiles.removable_drives()}:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="그 USB가 보이지 않습니다. 꽂은 뒤 다시 고르세요.")
        folder = Path(body.drive + "\\") / "이음노트 백업"
        try:
            folder.mkdir(exist_ok=True)
        except OSError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="그 USB에 폴더를 만들지 못했습니다(쓰기 금지 · 꽉 참).") from None
        profile.backup_dir = str(folder)
    else:
        profile.backup_dir = ""
    profile.save()
    note(db, admin, "backup_folder", "usb" if body.drive else "default")
    profiles.request_restart(profile.slug)
    return {"folder": profile.backup_dir or str(profile.folder / "backups"), "restarting": True}


@router.get("/system/backup/export")
def export_backup(admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    """지금 백업해서 그 파일을 내려준다 — USB · 다른 PC로 옮겨 '백업에서 가져오기'"""
    my_profile()
    db_file = my_db_file(db)
    try:
        made = backups.run(db_file, "manual", admin.id)
    except backups.Busy:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="백업이 이미 진행 중입니다. 잠시 뒤 다시 눌러 주세요.") from None
    except backups.BackupError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=error.message) from None
    if made is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="백업할 기록이 아직 없습니다.")
    note(db, admin, "backup_export", made.name)
    return FileResponse(made, filename=made.name, media_type="application/octet-stream")


@router.post("/system/backup/open", status_code=status.HTTP_204_NO_CONTENT)
def open_backup_folder(_admin: Annotated[Counselor, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]):
    my_profile()
    folder = backups.folder_for(my_db_file(db))
    if not IS_WINDOWS or not folder.is_dir():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="백업 폴더가 아직 없습니다.")
    os.startfile(folder)


@router.post("/system/restore", response_model=RestoreOut, status_code=status.HTTP_201_CREATED)
def restore_school(db: Annotated[Session, Depends(get_db)], token: Annotated[str | None, Depends(optional_scheme)],
                   email: Annotated[str, Form(min_length=3, max_length=200)], password: Annotated[str, Form(min_length=1, max_length=200)], file: Annotated[UploadFile, File()]):
    """백업 파일 + 그 학교의 이메일 · 비밀번호 → 머리의 싼 열쇠를 풀어 새 학교. 설치 직후(상담사 0명)면 로그인 없이 받고 바로 그 학교로 다시 켠다"""
    first = setup_needed(db)
    admin = None
    if not first:
        if not token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="로그인이 필요합니다.")
        admin = require_admin(get_current_counselor(token, db))
    current = my_profile()
    staging = profiles.downloads_dir() / "restore"
    staging.mkdir(parents=True, exist_ok=True)
    inbak = staging / f"{secrets.token_hex(6)}.inbak"
    try:
        with open(inbak, "wb") as out:
            shutil.copyfileobj(file.file, out, length=1024 * 1024)
        with open(inbak, "rb") as handle:
            head_bytes = handle.read(backup_format.HEAD_MAX)
        try:
            head = backup_format.read_head(head_bytes)
        except backup_format.BackupFileError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from None
        wraps = head.meta.get("wraps") if isinstance(head.meta.get("wraps"), dict) else {}
        key = keywrap.unwrap(password, str(wraps.get(email.strip().lower(), "")))
        if not key or not profiles.RECOVERY_CODE.match(key) or crypto.derive_key(_raw_key(key), b"ieumnote/backup-id/v1")[:8] != head.key_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이메일 또는 비밀번호가 맞지 않거나, 이 백업 파일에 그 상담사가 없습니다.")
        name = str(head.meta.get("school") or "").strip() or "가져온 학교"
        try:
            made = profiles.restore_profile(name, key, inbak)
        except RuntimeError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)[:300]) from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    restarting = False
    if first:
        profiles.mark_cleanup(current.slug)   # 비어 있던 '우리 학교'는 다시 켤 때 지운다
        profiles.request_restart(made.slug)
        restarting = True
    elif admin is not None:
        note(db, admin, "school_restore", made.slug)
    return {"slug": made.slug, "name": made.name, "restarting": restarting}
