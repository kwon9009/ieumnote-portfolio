"""실적 내보내기 (F9-b, 결정 56): 나이스 업로드 파일.

GET  /exports/neis            내 나이스 줄(기간 · 아직 안 올린 줄) — 올릴 줄 · 채울 줄
POST /exports/neis/file       엑셀(16열) — 올릴 줄만, 상담제목을 매기고 고정, 값 셋은 학교 설정 · 내 나이스 값(F14-a), 접속기록 export_neis
POST /exports/neis/uploaded   '나이스에 올렸음' 표시 · 취소 — 접속기록 mark_neis
GET  /exports/ledger          상담관리대장 줄(기간) — 접속기록 view_ledger (F9-b-②)
POST /exports/ledger/file     대장 엑셀 — 접속기록 export_ledger
POST /exports/ledger/submitted '결재 올림' 표시(기간 끝) — 접속기록 mark_ledger
GET  /exports/results         검사 결과 줄(기간, 내 담당 학생의 마친 실시) — 접속기록 view_results (F9-c)
POST /exports/results/file    검사 결과 엑셀 — 접속기록 export_results
GET  /exports/summary         실적 집계(기간) — 수만이라 접속기록 없음 (F9-c)
POST /exports/summary/file    실적 집계 엑셀 — 접속기록 export_summary
GET  /exports/record/{student_id}       학생별 상담기록(서식 4 칸) — 접속기록 export_record (F9-b-③)
GET  /exports/certificate/{student_id}  상담 사실 확인서 재료(기간) — 접속기록 export_certificate
GET  /exports/forms/{kind}    문서 양식(대장 · 기록 · 확인서) — 고친 것 또는 공식 기본 양식 (F9-b-④)
PUT  /exports/forms/{kind}    양식 저장(학교 공용) — 접속기록 edit_form
DELETE /exports/forms/{kind}  기본 양식으로 — 접속기록 edit_form

파일을 내려받았다고 올린 것은 아니다(업로드가 실패할 수 있다) — 올렸음은 상담사가 누른다. 파일엔 이름이 없고, 화면의 이름은 이 상담사의 학생뿐이다.
"""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_student
from ..models import AuditLog, Counselor, ScheduleItem, SessionNote, Student
from ..schemas.exports import (CertificateOut, FormOut, FormSpecIn, LedgerFileIn, LedgerOut, LedgerSubmitIn, LedgerSubmitOut, NeisFileIn, NeisListOut, RecordOut,
                               ResultsFileIn, ResultsOut, SummaryFileIn, SummaryOut, UploadedIn, UploadedOut)
from ..services.exports import (assign_titles, certificate, ledger_rows, ledger_workbook, neis_rows, neis_workbook, period_label, result_rows, results_workbook,
                                student_record, summary, summary_workbook)
from ..services.forms import KINDS, check_spec, form_out, load_spec, reset_spec, save_spec
from ..services.settings import my_values, school_values   # 나이스 파일의 상담분류 · 상담사소속(내 값) · Wee설치여부(학교 설정), F14-a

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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="내보낼 줄이 없습니다. 미입력 항목을 먼저 입력해 주세요.")
    assign_titles(db, counselor, ready)
    label = f"{body.start or ''}_{body.end or ''}".strip("_") or ("pending" if body.pending else "all")   # 파일 이름: 기간 또는 안 올린 줄
    db.add(AuditLog(counselor_id=counselor.id, action="export_neis", target_type="counselor", target_id=counselor.id,
                    detail=f"{label} {len(ready)}줄" + (" 안 올린 줄만" if body.pending else "")))
    db.commit()
    mine = my_values(counselor)   # 값 셋은 학교 설정 · 내 나이스 값에서(F14-a) — 화면이 보내던 값은 더 받지 않는다
    data = neis_workbook(ready, mine["neis_category"], school_values(db)["wee"], mine["neis_affiliation"])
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
    return {"rows": [row.out() for row in rows], "title": period_label(start, end, load_spec(db, "ledger")[0]["title"]), "ledger_until": counselor.ledger_until}


@router.post("/ledger/file")
def ledger_file(
    body: LedgerFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """대장 엑셀 — 결재 붙임. 줄이 없어도 빈 대장을 준다(그 달에 상담이 없었다는 문서). 열은 양식(F9-b-④)대로"""
    _check_period(body.start, body.end)
    rows = ledger_rows(db, counselor, body.start, body.end)
    spec = load_spec(db, "ledger")[0]
    db.add(AuditLog(counselor_id=counselor.id, action="export_ledger", target_type="counselor", target_id=counselor.id,
                    detail=f"{body.start}~{body.end} {len(rows)}줄" + (" 이름 가림" if body.hide_names else "")))
    db.commit()
    return _xlsx(ledger_workbook(rows, period_label(body.start, body.end, spec["title"]), body.hide_names, spec), f"ledger_{body.start}_{body.end}")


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


# ── 검사 결과 파일 · 실적 집계 (F9-c, 결정 81) ──
@router.get("/results", response_model=ResultsOut)
def read_results(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기간의 검사 결과 줄 — 이름 · 점수 · 위기가 한 화면에 실리므로 열람 기록 한 줄(view_results)"""
    _check_period(start, end)
    rows, unfinished = result_rows(db, counselor, start, end)
    db.add(AuditLog(counselor_id=counselor.id, action="view_results", target_type="counselor", target_id=counselor.id, detail=f"{start}~{end} {len(rows)}줄"))
    db.commit()
    return {"rows": [row.out() for row in rows], "title": period_label(start, end, "검사 결과"), "unfinished": unfinished}


@router.post("/results/file")
def results_file(
    body: ResultsFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검사 결과 엑셀 — 줄이 없어도 빈 표를 준다"""
    _check_period(body.start, body.end)
    rows, _ = result_rows(db, counselor, body.start, body.end)
    db.add(AuditLog(counselor_id=counselor.id, action="export_results", target_type="counselor", target_id=counselor.id,
                    detail=f"{body.start}~{body.end} {len(rows)}줄" + (" 이름 가림" if body.hide_names else "")))
    db.commit()
    return _xlsx(results_workbook(rows, period_label(body.start, body.end, "검사 결과"), body.hide_names), f"results_{body.start}_{body.end}")


@router.get("/summary", response_model=SummaryOut)
def read_summary(
    start: date,
    end: date,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기간의 실적 집계 — 수만 보이므로 열람 기록은 없다"""
    _check_period(start, end)
    return summary(db, counselor, start, end)


@router.post("/summary/file")
def summary_file(
    body: SummaryFileIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """실적 집계 엑셀"""
    _check_period(body.start, body.end)
    data = summary(db, counselor, body.start, body.end)
    db.add(AuditLog(counselor_id=counselor.id, action="export_summary", target_type="counselor", target_id=counselor.id, detail=f"{body.start}~{body.end}"))
    db.commit()
    return _xlsx(summary_workbook(data), f"summary_{body.start}_{body.end}")


# ── 학생별 상담기록 · 상담 사실 확인서 (F9-b-③) ──
@router.get("/record/{student_id}", response_model=RecordOut)
def read_record(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: date | None = None,
    end: date | None = None,
):
    """한 학생의 상담 기록 전부(기간을 주면 그 안의 일지만) — 상세 일지가 다 실리므로 열람 기록 한 줄(export_record)"""
    _check_period(start, end)
    body = student_record(db, student, start, end)
    db.add(AuditLog(counselor_id=counselor.id, action="export_record", target_type="student", target_id=student.id, detail=f"{len(body['notes'])}건"))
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
    """상담 사실 확인서의 재료 — 회기 일시와 상담구분뿐. 외부 제출 문서라 접속기록(export_certificate)"""
    _check_period(start, end)
    body = certificate(db, student, start, end)
    db.add(AuditLog(counselor_id=counselor.id, action="export_certificate", target_type="student", target_id=student.id, detail=f"{start}~{end} {len(body['sessions'])}회"))
    db.commit()
    return body


# ── 문서 양식 (F9-b-④, 결정 77) — 대장 · 기록 · 확인서의 칸을 화면에서 고친다. 학교 공용 한 줄, 기본은 공식 양식 ──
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
    """문서의 양식 — 고친 것이 있으면 그것, 없으면 공식 기본 양식. 편집 화면이 쓸 자료 칸 설명도 같이"""
    return form_out(db, _kind(kind))


@router.put("/forms/{kind}", response_model=FormOut)
def write_form(
    kind: str,
    body: FormSpecIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """양식 저장 — 학교 공용 한 줄(기본 양식과 같으면 줄을 지운다). 문서에 맞지 않으면 422. 접속기록 edit_form"""
    kind = _kind(kind)
    try:
        spec = check_spec(kind, body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    save_spec(db, kind, spec, counselor)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_form", target_type="form", target_id=None, detail=f"{kind} 양식 고침"))
    db.commit()
    return form_out(db, kind)


@router.delete("/forms/{kind}", response_model=FormOut)
def reset_form(
    kind: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기본(공식) 양식으로 — 고친 줄을 지운다. 접속기록 edit_form"""
    kind = _kind(kind)
    reset_spec(db, kind)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_form", target_type="form", target_id=None, detail=f"{kind} 기본 양식으로"))
    db.commit()
    return form_out(db, kind)
