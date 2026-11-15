"""종이 검사지 주소 (F8): 인쇄 배치표 받기 · 찍은 검사지 읽기. 자기 학생의 종이 실시만."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, get_open_run, usable_assessments
from ..models import Assessment, AssessmentRun, Counselor
from ..schemas.paper import InterviewSheet, ScanResult, SheetLayout
from ..services.paper import SheetError, has_interview_sheet, interview_sheet, is_printable, read_sheet, sheet_layout

router = APIRouter()

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 휴대폰 사진 한 장은 2~6MB


@router.get("/assessments/{assessment_id}/sheet", response_model=SheetLayout)
def read_sheet_layout(
    assessment_id: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """인쇄 배치표 — 화면이 이대로 검사지를 그려 인쇄한다. 쓸 수 없는 검사나 인쇄용이 없는 검사면 404."""
    assessment = usable_assessments(db, counselor).filter(Assessment.id == assessment_id).first()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")
    if not is_printable(assessment.definition):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="인쇄용 검사지가 없는 검사입니다.")
    return sheet_layout(assessment.definition)


@router.get("/assessments/{assessment_id}/interview-sheet", response_model=InterviewSheet)
def read_interview_sheet(
    assessment_id: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """면담 검사지 (F23-b): 화면이 이대로 그려 인쇄한다. 쓸 수 없는 검사나 면담 검사지가 없는 검사면 404."""
    assessment = usable_assessments(db, counselor).filter(Assessment.id == assessment_id).first()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")
    if not has_interview_sheet(assessment.definition):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="인쇄용 검사지가 없는 검사입니다.")
    return interview_sheet(assessment.definition)


@router.post("/runs/{run_id}/scan", response_model=ScanResult)
def scan_sheet(
    file: UploadFile,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """찍은 검사지를 읽어 답을 돌려준다. 아무것도 저장하지 않는다 — 상담사가 화면에서 확인하고 '채점하기'를 눌러야 평소처럼 저장된다.
    종이 실시가 아니면 409, 사진을 못 읽거나 다른 검사의 검사지면 422(이유를 그대로)."""
    if run.mode != "paper":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="종이로 실시한 검사가 아닙니다.")
    data = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="사진이 너무 큽니다 (15MB까지).")
    printable = [one.definition for one in db.query(Assessment).filter(Assessment.status == "active").all() if is_printable(one.definition)]
    try:
        reading = read_sheet(data, printable)
    except SheetError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    if reading.assessment_id != run.assessment_id:
        name = next(one["name"] for one in printable if one["id"] == reading.assessment_id)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"이 사진은 {name} 검사지입니다. 지금 입력하는 검사는 {run.assessment.name}입니다.")
    return reading
