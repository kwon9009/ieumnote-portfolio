"""실적 내보내기 API. 나이스 업로드 파일, 상담관리대장, 검사 결과, 실적 집계, 상담기록, 확인서, 문서 양식.

파일을 내려받은 것만으로는 업로드한 것으로 보지 않는다. 나이스 업로드가 실패할 수 있어 상담사가 직접 표시한다.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_student
from ..models import AuditLog, Counselor, ScheduleItem, SessionNote, Student
from ..schemas.exports import (
    CertificateOut,
    FormOut,
    FormSpecIn,
    LedgerFileIn,
    LedgerOut,
    LedgerSubmitIn,
    LedgerSubmitOut,
    NeisFileIn,
    NeisListOut,
    RecordOut,
    ResultsFileIn,
    ResultsOut,
    SummaryFileIn,
    SummaryOut,
    UploadedIn,
    UploadedOut,
)
from ..services.exports import (
    assign_titles,
    certificate,
    ledger_rows,
    ledger_workbook,
    neis_rows,
    neis_workbook,
    period_label,
    result_rows,
    results_workbook,
    student_record,
    summary,
    summary_workbook,
)
from ..services.forms import KINDS, check_spec, form_out, load_spec, reset_spec, save_spec
from ..services.settings import my_values, school_values

router = APIRouter(prefix="/exports", tags=["exports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx(data: bytes, name: str) -> Response:
    return Response(
        content=data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'}
    )


def _check_period(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="끝 날짜가 시작 날짜보다 앞섭니다."
        )
    if start is not None and end is not None and (end - start).days > 400:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기간은 1년 안으로 잡아 주세요.")


def _list_out(rows) -> dict:
    return {
        "rows": [row.out() for row in rows],
        "ready": sum(row.ready for row in rows),
        "fill": sum(not row.ready for row in rows),
        "uploaded": sum(row.uploaded_at is not None for row in rows),
    }


@router.get("/neis", response_model=NeisListOut)
def list_neis(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: date | None = None,
    end: date | None = None,
    pending: bool = True,
):
    """나이스에 올릴 기록 목록. 시작일과 종료일을 포함하고, 비우면 전체."""
    _check_period(start, end)
    return _list_out(neis_rows(db, counselor, start, end, pending))


@router.post("/neis/file")
def neis_file(
    body: NeisFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """나이스 업로드용 엑셀. 제목이 없는 기록에는 '날짜_번호'를 매겨 저장한다."""
    _check_period(body.start, body.end)
    ready = [row for row in neis_rows(db, counselor, body.start, body.end, body.pending) if row.ready]
    if not ready:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="내보낼 줄이 없습니다. 미입력 항목을 먼저 입력해 주세요."
        )
    assign_titles(db, counselor, ready)
    label = f"{body.start or ''}_{body.end or ''}".strip("_") or ("pending" if body.pending else "all")
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_neis",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{label} {len(ready)}줄" + (" 안 올린 줄만" if body.pending else ""),
        )
    )
    db.commit()
    mine = my_values(counselor)
    data = neis_workbook(ready, mine["neis_category"], school_values(db)["wee"], mine["neis_affiliation"])
    return _xlsx(data, f"neis_{label}")


@router.post("/neis/uploaded", response_model=UploadedOut)
def mark_uploaded(
    body: UploadedIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """나이스 업로드 완료로 표시하거나 취소한다. 내 기록이 아닌 번호는 건너뛴다."""
    note_ids, schedule_ids = set(), set()
    for key in body.keys:
        source, _, number = key.partition(":")
        if not number.isdigit():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="줄 표시가 올바르지 않습니다."
            )
        (note_ids if source == "note" else schedule_ids if source == "schedule" else set()).add(int(number))
    when = now_kst() if body.uploaded else None
    updated = 0
    if note_ids:
        for note in db.query(SessionNote).filter(
            SessionNote.id.in_(note_ids), SessionNote.counselor_id == counselor.id, SessionNote.discarded_at.is_(None)
        ):
            note.neis_uploaded_at = when
            updated += 1
    if schedule_ids:
        for item in db.query(ScheduleItem).filter(
            ScheduleItem.id.in_(schedule_ids), ScheduleItem.counselor_id == counselor.id
        ):
            item.neis_uploaded_at = when
            updated += 1
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="mark_neis",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{'올림' if body.uploaded else '취소'} {updated}줄",
        )
    )
    db.commit()
    return {"updated": updated}


@router.get("/ledger", response_model=LedgerOut)
def read_ledger(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """상담관리대장. 학생 이름과 상담 내용이 있어 열람 기록을 남긴다."""
    _check_period(start, end)
    rows = ledger_rows(db, counselor, start, end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="view_ledger",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{start}~{end} {len(rows)}줄",
        )
    )
    db.commit()
    return {
        "rows": [row.out() for row in rows],
        "title": period_label(start, end, load_spec(db, "ledger")[0]["title"]),
        "ledger_until": counselor.ledger_until,
    }


@router.post("/ledger/file")
def ledger_file(
    body: LedgerFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """상담관리대장 엑셀. 기록이 없어도 빈 대장을 만든다."""
    _check_period(body.start, body.end)
    rows = ledger_rows(db, counselor, body.start, body.end)
    spec = load_spec(db, "ledger")[0]
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_ledger",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{body.start}~{body.end} {len(rows)}줄" + (" 이름 가림" if body.hide_names else ""),
        )
    )
    db.commit()
    return _xlsx(
        ledger_workbook(rows, period_label(body.start, body.end, spec["title"]), body.hide_names, spec),
        f"ledger_{body.start}_{body.end}",
    )


@router.post("/ledger/submitted", response_model=LedgerSubmitOut)
def ledger_submitted(
    body: LedgerSubmitIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """이 날짜까지의 대장을 결재 올린 것으로 표시한다. 다음 대장은 그다음 날부터 시작한다."""
    counselor.ledger_until = body.until
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="mark_ledger",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{body.until or '지움'}",
        )
    )
    db.commit()
    return {"ledger_until": counselor.ledger_until}


@router.get("/results", response_model=ResultsOut)
def read_results(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기간 안의 검사 결과. 열람 기록을 남긴다."""
    _check_period(start, end)
    rows, unfinished = result_rows(db, counselor, start, end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="view_results",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{start}~{end} {len(rows)}줄",
        )
    )
    db.commit()
    return {
        "rows": [row.out() for row in rows],
        "title": period_label(start, end, "검사 결과"),
        "unfinished": unfinished,
    }


@router.post("/results/file")
def results_file(
    body: ResultsFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검사 결과 엑셀."""
    _check_period(body.start, body.end)
    rows, _ = result_rows(db, counselor, body.start, body.end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_results",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{body.start}~{body.end} {len(rows)}줄" + (" 이름 가림" if body.hide_names else ""),
        )
    )
    db.commit()
    return _xlsx(
        results_workbook(rows, period_label(body.start, body.end, "검사 결과"), body.hide_names),
        f"results_{body.start}_{body.end}",
    )


@router.get("/summary", response_model=SummaryOut)
def read_summary(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기간 안의 실적 집계. 학생 정보가 없어 열람 기록은 남기지 않는다."""
    _check_period(start, end)
    return summary(db, counselor, start, end)


@router.post("/summary/file")
def summary_file(
    body: SummaryFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """실적 집계 엑셀."""
    _check_period(body.start, body.end)
    data = summary(db, counselor, body.start, body.end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_summary",
            target_type="counselor",
            target_id=counselor.id,
            detail=f"{body.start}~{body.end}",
        )
    )
    db.commit()
    return _xlsx(summary_workbook(data), f"summary_{body.start}_{body.end}")


@router.get("/record/{student_id}", response_model=RecordOut)
def read_record(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: date | None = None,
    end: date | None = None,
):
    """학생 한 명의 상담 기록. 기간을 주면 그 안의 상담일지만 담는다. 열람 기록을 남긴다."""
    _check_period(start, end)
    body = student_record(db, student, start, end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_record",
            target_type="student",
            target_id=student.id,
            detail=f"{len(body['notes'])}건",
        )
    )
    db.commit()
    return body


@router.get("/certificate/{student_id}", response_model=CertificateOut)
def read_certificate(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: date,
    end: date,
):
    """상담 사실 확인서에 들어갈 상담 일시와 구분. 열람 기록을 남긴다."""
    _check_period(start, end)
    body = certificate(db, student, start, end)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="export_certificate",
            target_type="student",
            target_id=student.id,
            detail=f"{start}~{end} {len(body['sessions'])}회",
        )
    )
    db.commit()
    return body


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="없는 양식입니다.")
    return kind


@router.get("/forms/{kind}", response_model=FormOut)
def read_form(
    kind: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """문서 양식. 고친 양식이 없으면 기본 양식을 준다."""
    return form_out(db, _kind(kind))


@router.put("/forms/{kind}", response_model=FormOut)
def write_form(
    kind: str,
    body: FormSpecIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """문서 양식을 저장한다. 학교에서 함께 쓴다."""
    kind = _kind(kind)
    try:
        spec = check_spec(kind, body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    save_spec(db, kind, spec, counselor)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_form",
            target_type="form",
            target_id=None,
            detail=f"{kind} 양식 고침",
        )
    )
    db.commit()
    return form_out(db, kind)


@router.delete("/forms/{kind}", response_model=FormOut)
def reset_form(
    kind: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기본 양식으로 되돌린다."""
    kind = _kind(kind)
    reset_spec(db, kind)
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="edit_form",
            target_type="form",
            target_id=None,
            detail=f"{kind} 기본 양식으로",
        )
    )
    db.commit()
    return form_out(db, kind)
