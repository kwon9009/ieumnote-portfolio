"""실적 내보내기 (F9-b, 결정 56): 나이스 업로드 파일.

GET  /exports/neis            내 나이스 줄(기간 · 아직 안 올린 줄) — 올릴 줄 · 채울 줄
POST /exports/neis/file       엑셀(18열) — 올릴 줄만, 상담제목을 매기고 고정, 접속기록 export_neis
POST /exports/neis/uploaded   '나이스에 올렸음' 표시 · 취소 — 접속기록 mark_neis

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
from ..schemas.exports import NeisFileIn, NeisListOut, UploadedIn, UploadedOut
from ..services.exports import assign_titles, neis_rows, neis_workbook

router = APIRouter(prefix="/exports", tags=["exports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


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
    if start is not None and end is not None and end < start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="끝 날짜가 시작 날짜보다 앞섭니다.")
    return _list_out(neis_rows(db, counselor, start, end, pending))


@router.post("/neis/file")
def neis_file(
    body: NeisFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """엑셀 파일 — 올릴 줄만. 제목이 없는 줄에 '날짜_번호'를 매겨 저장한다(한 번 매기면 고정). 채울 줄만 있으면 404"""
    if body.start is not None and body.end is not None and body.end < body.start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="끝 날짜가 시작 날짜보다 앞섭니다.")
    ready = [row for row in neis_rows(db, counselor, body.start, body.end, body.pending) if row.ready]
    if not ready:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="내보낼 줄이 없습니다. 채울 줄을 먼저 채워 주세요.")
    assign_titles(db, counselor, ready)
    label = f"{body.start or ''}_{body.end or ''}".strip("_") or ("pending" if body.pending else "all")   # 파일 이름: 기간 또는 안 올린 줄
    db.add(AuditLog(counselor_id=counselor.id, action="export_neis", target_type="counselor", target_id=counselor.id,
                    detail=f"{label} {len(ready)}줄" + (" 안 올린 줄만" if body.pending else "")))
    db.commit()
    data = neis_workbook(ready, body.values.category, body.values.wee, body.values.affiliation)
    return Response(content=data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="neis_{label}.xlsx"'})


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
