"""실적 내보내기 (F9-b, 결정 56): 나이스 업로드 파일.

GET  /exports/neis            내 나이스 줄(기간 · 아직 안 올린 줄) — 올릴 줄 · 채울 줄
POST /exports/neis/file       엑셀(18열) — 올릴 줄만, 상담제목을 매기고 고정, 접속기록 export_neis
POST /exports/neis/uploaded   '나이스에 올렸음' 표시 · 취소 — 접속기록 mark_neis
GET  /exports/ledger          상담관리대장 줄(기간) — 접속기록 view_ledger (F9-b-②)
POST /exports/ledger/file     대장 엑셀 — 접속기록 export_ledger
POST /exports/ledger/submitted '결재 올림' 표시(기간 끝) — 접속기록 mark_ledger
GET  /exports/crisis          위기 학생 명단 — 접속기록 view_crisis
POST /exports/crisis/file     명단 엑셀 — 접속기록 export_crisis

파일을 내려받았다고 올린 것은 아니다(업로드가 실패할 수 있다) — 올렸음은 상담사가 누른다. 파일엔 이름이 없고, 화면의 이름은 이 상담사의 학생뿐이다.
"""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor, ScheduleItem, SessionNote
from ..schemas.exports import CrisisOut, LedgerFileIn, LedgerOut, LedgerSubmitIn, LedgerSubmitOut, NeisFileIn, NeisListOut, UploadedIn, UploadedOut
from ..services.exports import assign_titles, crisis_rows, crisis_workbook, ledger_rows, ledger_workbook, neis_rows, neis_workbook, period_label

router = APIRouter(prefix="/exports", tags=["exports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx(data: bytes, name: str) -> Response:
    return Response(content=data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


def _check_period(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and end < start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="끝 날짜가 시작 날짜보다 앞섭니다.")
    if start is not None and end is not None and (end - start).days > 400:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기간은 1년 안으로 잡아 주세요.")


def _list_out(rows) -> dict:
    return {"rows": [row.out() for row in rows], "ready": sum(row.ready for row in rows), "fill": sum(not row.ready for row in rows),
            "uploaded": sum(row.uploaded_at is not None for row in rows)}


@router.get("/neis", response_model=NeisListOut)
def list_neis(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: date | None = None,
    end: date | None = None,
    pending: bool = True,
):
    """내 나이스 줄 — 날짜는 포함, 비우면 제한 없음. pending이면 아직 안 올린 줄만"""
    _check_period(start, end)
    return _list_out(neis_rows(db, counselor, start, end, pending))


@router.post("/neis/file")
def neis_file(
    body: NeisFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """엑셀 파일 — 올릴 줄만. 제목이 없는 줄에 '날짜_번호'를 매겨 저장한다(한 번 매기면 고정). 채울 줄만 있으면 404"""
    _check_period(body.start, body.end)
    ready = [row for row in neis_rows(db, counselor, body.start, body.end, body.pending) if row.ready]
    if not ready:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="내보낼 줄이 없습니다. 채울 줄을 먼저 채워 주세요.")
    assign_titles(db, counselor, ready)
    label = f"{body.start or ''}_{body.end or ''}".strip("_") or ("pending" if body.pending else "all")   # 파일 이름: 기간 또는 안 올린 줄
    db.add(AuditLog(counselor_id=counselor.id, action="export_neis", target_type="counselor", target_id=counselor.id,
                    detail=f"{label} {len(ready)}줄" + (" 안 올린 줄만" if body.pending else "")))
    db.commit()
    data = neis_workbook(ready, body.values.category, body.values.wee, body.values.affiliation)
    return _xlsx(data, f"neis_{label}")


@router.post("/neis/uploaded", response_model=UploadedOut)
def mark_uploaded(
    body: UploadedIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """'나이스에 올렸음' 표시(또는 취소) — 내 줄만, 남의 줄 · 없는 줄은 조용히 건너뛴다"""
    note_ids, schedule_ids = set(), set()
    for key in body.keys:
        source, _, number = key.partition(":")
        if not number.isdigit():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="줄 표시가 올바르지 않습니다.")
        (note_ids if source == "note" else schedule_ids if source == "schedule" else set()).add(int(number))
    when = now_kst() if body.uploaded else None
    updated = 0
    if note_ids:
        for note in db.query(SessionNote).filter(SessionNote.id.in_(note_ids), SessionNote.counselor_id == counselor.id, SessionNote.discarded_at.is_(None)):
            note.neis_uploaded_at = when
            updated += 1
    if schedule_ids:
        for item in db.query(ScheduleItem).filter(ScheduleItem.id.in_(schedule_ids), ScheduleItem.counselor_id == counselor.id):
            item.neis_uploaded_at = when
            updated += 1
    db.add(AuditLog(counselor_id=counselor.id, action="mark_neis", target_type="counselor", target_id=counselor.id,
                    detail=f"{'올림' if body.uploaded else '취소'} {updated}줄"))
    db.commit()
    return {"updated": updated}


# ── 상담관리대장 (F9-b-②) ──
@router.get("/ledger", response_model=LedgerOut)
def read_ledger(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기간의 대장 줄 — 이름 · 한 줄 · 다음 계획이 한 화면에 실리므로 열람 기록 한 줄(view_ledger)"""
    _check_period(start, end)
    rows = ledger_rows(db, counselor, start, end)
    db.add(AuditLog(counselor_id=counselor.id, action="view_ledger", target_type="counselor", target_id=counselor.id, detail=f"{start}~{end} {len(rows)}줄"))
    db.commit()
    return {"rows": [row.out() for row in rows], "title": period_label(start, end), "ledger_until": counselor.ledger_until}


@router.post("/ledger/file")
def ledger_file(
    body: LedgerFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """대장 엑셀 — 결재 붙임. 줄이 없어도 빈 대장을 준다(그 달에 상담이 없었다는 문서)"""
    _check_period(body.start, body.end)
    rows = ledger_rows(db, counselor, body.start, body.end)
    db.add(AuditLog(counselor_id=counselor.id, action="export_ledger", target_type="counselor", target_id=counselor.id,
                    detail=f"{body.start}~{body.end} {len(rows)}줄" + (" 이름 가림" if body.hide_names else "")))
    db.commit()
    return _xlsx(ledger_workbook(rows, period_label(body.start, body.end), body.hide_names), f"ledger_{body.start}_{body.end}")


@router.post("/ledger/submitted", response_model=LedgerSubmitOut)
def ledger_submitted(
    body: LedgerSubmitIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """'결재 올림' — 이 날짜까지의 대장을 올렸다(다음 대장은 그 다음 날부터). null이면 표시를 지운다"""
    counselor.ledger_until = body.until
    db.add(AuditLog(counselor_id=counselor.id, action="mark_ledger", target_type="counselor", target_id=counselor.id, detail=f"{body.until or '지움'}"))
    db.commit()
    return {"ledger_until": counselor.ledger_until}


# ── 위기 학생 명단 (F9-b-②) ──
@router.get("/crisis", response_model=CrisisOut)
def read_crisis(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """관심군 · 자살위험 · 주의 이상 케이스의 내 학생 — 연락처까지 한 화면이라 열람 기록(view_crisis)"""
    rows = crisis_rows(db, counselor)
    db.add(AuditLog(counselor_id=counselor.id, action="view_crisis", target_type="counselor", target_id=counselor.id, detail=f"{len(rows)}명"))
    db.commit()
    return {"rows": rows, "made_at": now_kst()}


@router.post("/crisis/file")
def crisis_file(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    rows = crisis_rows(db, counselor)
    made = now_kst()
    db.add(AuditLog(counselor_id=counselor.id, action="export_crisis", target_type="counselor", target_id=counselor.id, detail=f"{len(rows)}명"))
    db.commit()
    return _xlsx(crisis_workbook(rows, f"위기 학생 명단 ({made:%Y-%m-%d} 기준, {counselor.name})"), f"crisis_{made:%Y-%m-%d}")
