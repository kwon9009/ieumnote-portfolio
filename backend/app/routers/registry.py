"""검사 등록기 (F11, 결정 79) — '관리' 창의 '검사 관리' 화면이 쓴다.

GET    /assessments/registry          기본 제공 검사 + 우리 학교에서 등록한 검사(초안 · 사용 중지 포함) 목록
POST   /assessments/registry          새 검사 — 초안 또는 바로 등록(active면 정의 · 사용권 검사) — 접속기록 edit_assessment
GET    /assessments/registry/{id}     등록 검사 하나(양식 값) — 누구나 보고, 고치기는 등록자만
PUT    /assessments/registry/{id}     고치기 — 등록자만(403). 실시 기록이 있으면 문항 · 보기 · 채점은 못 바꾼다(409)
DELETE /assessments/registry/{id}     삭제 — 등록자의 초안만(그 밖은 409 · 사용 중지로)
GET    /assessments/import/template   엑셀 양식(검사 · 보기 · 문항 시트)
POST   /assessments/import            채운 엑셀 → 양식 값(저장하지 않는다). 틀린 줄은 422 한 줄

사용권 확인 책임은 등록자에게 있다(화면의 확인 문장). 등록할 수 있는 검사는 학교 자체 제작 · 사용 조건을 확인한 공개 척도 · 서면 허락을 받은 척도뿐이고(결정 80),
출판사가 파는 검사(MMPI · TCI 등)는 외부 검사 결과 기록(F10)으로 간다. 기본 제공 검사는 여기서 고칠 수 없다(data/assessments 파일이 기준).
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor
from ..models import Assessment, AssessmentRun, AuditLog, Counselor
from ..schemas.registry import ImportOut, RegistryIn, RegistryListOut, RegistryOut
from ..services.paper import has_interview_sheet, is_printable
from ..services.registry import (MAX_BYTES, RegistrationError, WorkbookError, build_definition, check_registration, new_id, parse_workbook, registry_out, run_count,
                                 structure, template_workbook)
from ..services.scoring import is_crisis_item

router = APIRouter()
STATUS_WORDS = {"draft": "초안 저장", "active": "등록", "retired": "사용 중지"}


def _names(db: Session) -> dict[int, str]:
    return {row.id: row.name for row in db.query(Counselor.id, Counselor.name)}


def _registered(db: Session, assessment_id: str) -> Assessment:
    assessment = db.get(Assessment, assessment_id)
    if assessment is None or assessment.owner_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="없는 등록 검사입니다.")
    return assessment


def _mine(assessment: Assessment, counselor: Counselor) -> None:
    if assessment.owner_id != counselor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="등록한 상담사만 수정할 수 있습니다.")


def _apply(db: Session, assessment: Assessment, body: RegistryIn, counselor: Counselor) -> None:
    """양식 값을 검사 줄에 넣는다 — 등록(active)이면 정의 · 사용권을 검사(422), 실시 기록이 있으면 구조가 같아야 한다(409). commit은 부르는 쪽"""
    definition = build_definition(assessment.id, body.model_dump())
    if assessment.definition:   # 고치기: 구조(보기 · 문항 · 채점)가 바뀌면 판을 올린다 — 실시 기록이 있으면 못 바꾼다(정의 검사보다 먼저 — 까닭이 하나로 보이게)
        changed = structure(definition) != structure(assessment.definition)
        if changed and run_count(db, assessment.id) > 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 실시한 검사라 문항, 보기, 채점은 수정할 수 없습니다. 사용 중지하고 새 검사로 등록하세요.")
        old = assessment.definition.get("version", "1")
        definition["version"] = str(int(old) + 1) if changed and old.isdigit() else old
    if body.status == "active":
        try:
            check_registration(definition, body.license.confirmed)
        except RegistrationError as error:   # detail은 한 줄 + 칸별 목록 — 화면이 칸 아래에 하나씩 띄운다
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail={"message": str(error), "problems": [{"field": field, "message": message} for field, message in error.problems]}) from error
    assessment.name = definition["name"] or "(이름 없음)"
    assessment.definition = definition
    assessment.version = definition["version"]
    assessment.owner_id = counselor.id if assessment.owner_id is None else assessment.owner_id
    assessment.visibility = body.visibility
    assessment.status = body.status
    assessment.license_confirmed = body.license.confirmed
    assessment.license_note = body.license.basis.strip() or None


@router.get("/assessments/registry", response_model=RegistryListOut)
def list_registry(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검사 관리 화면의 두 표 — 기본 제공(사용 중인 것) · 등록 검사 전부(남의 초안도 이름만 보인다). 접속기록 없음(학생 정보가 없다)"""
    names = _names(db)
    counts: dict[str, int] = {}   # 검사마다 실시 기록 수 — 등록 검사 표의 '실시' 칸
    for (assessment_id,) in db.query(AssessmentRun.assessment_id).all():
        counts[assessment_id] = counts.get(assessment_id, 0) + 1
    builtin = db.query(Assessment).filter(Assessment.owner_id.is_(None), Assessment.status == "active").order_by(Assessment.name).all()
    registered = db.query(Assessment).filter(Assessment.owner_id.is_not(None)).order_by(Assessment.created_at.desc(), Assessment.id).all()
    return {
        "builtin": [{
            "id": one.id, "name": one.name, "full_name": one.definition.get("full_name"), "topic": one.definition.get("topic"), "target": one.definition.get("target"),
            "item_count": len(one.definition["items"]), "has_crisis_item": any(is_crisis_item(one.definition, item["no"]) for item in one.definition["items"]),
            "printable": is_printable(one.definition), "interview_sheet": has_interview_sheet(one.definition), "status": one.status,
        } for one in builtin],
        "registered": [{
            "id": one.id, "name": one.name, "topic": one.definition.get("topic"), "item_count": len(one.definition.get("items", [])),
            "has_crisis_item": bool(one.definition.get("crisis_rule")), "owner_name": names.get(one.owner_id), "mine": one.owner_id == counselor.id,
            "visibility": one.visibility, "status": one.status, "run_count": counts.get(one.id, 0), "created_at": one.created_at,
        } for one in registered],
    }


@router.post("/assessments/registry", response_model=RegistryOut, status_code=status.HTTP_201_CREATED)
def create_registry(
    body: RegistryIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    assessment = Assessment(id=new_id(db), name="", definition={}, version="1", owner_id=counselor.id)
    _apply(db, assessment, body, counselor)
    db.add(assessment)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_assessment", target_type="assessment", target_id=None, detail=f"{assessment.id} {STATUS_WORDS[body.status]}"))
    db.commit()
    db.refresh(assessment)
    return registry_out(assessment, counselor.name, 0, True)


@router.get("/assessments/registry/{assessment_id}", response_model=RegistryOut)
def read_registry(
    assessment_id: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    assessment = _registered(db, assessment_id)
    return registry_out(assessment, _names(db).get(assessment.owner_id), run_count(db, assessment.id), assessment.owner_id == counselor.id)


@router.put("/assessments/registry/{assessment_id}", response_model=RegistryOut)
def update_registry(
    assessment_id: str,
    body: RegistryIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    assessment = _registered(db, assessment_id)
    _mine(assessment, counselor)
    _apply(db, assessment, body, counselor)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_assessment", target_type="assessment", target_id=None, detail=f"{assessment.id} {STATUS_WORDS[body.status]}"))
    db.commit()
    db.refresh(assessment)
    return registry_out(assessment, counselor.name, run_count(db, assessment.id), True)


@router.delete("/assessments/registry/{assessment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_registry(
    assessment_id: str,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """초안만 지운다 — 등록했던 검사는 실시 기록이 가리킬 수 있어 '사용 중지'로"""
    assessment = _registered(db, assessment_id)
    _mine(assessment, counselor)
    if assessment.status != "draft" or run_count(db, assessment.id) > 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="초안만 삭제할 수 있습니다. 등록한 검사는 사용 중지로 두세요.")
    db.delete(assessment)
    db.add(AuditLog(counselor_id=counselor.id, action="edit_assessment", target_type="assessment", target_id=None, detail=f"{assessment_id} 초안 삭제"))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/assessments/import/template")
def import_template(counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    """채워 올릴 엑셀 양식 — 검사 · 보기 · 문항 시트"""
    return Response(content=template_workbook(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="assessment_template.xlsx"'})


@router.post("/assessments/import", response_model=ImportOut)
def import_workbook(
    file: UploadFile,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
):
    """엑셀을 읽어 양식 값으로 — 아무것도 저장하지 않는다(화면이 칸을 채우고, 등록은 따로). 파일은 메모리에서만 읽고 남기지 않는다"""
    try:
        return parse_workbook(file.file.read(MAX_BYTES + 1), file.filename or "")
    except WorkbookError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
