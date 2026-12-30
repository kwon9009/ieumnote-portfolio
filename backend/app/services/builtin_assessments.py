"""기본 제공 검사를 DB에 넣는다.

data/assessments/*.json을 확인한 뒤 assessments 테이블에 넣거나 고친다. 여러 번 실행해도 된다.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Assessment
from .scoring import DefinitionError, check_definition, next_interviews

ASSESSMENTS_DIR = Path(__file__).resolve().parents[2] / "data" / "assessments"


def read_definitions(directory: Path = ASSESSMENTS_DIR) -> list[dict]:
    """폴더의 검사 정의를 모두 읽고 확인한다."""
    definitions = []
    for path in sorted(directory.glob("*.json")):
        try:
            definition = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise DefinitionError(f"{path.name}: JSON 형식 오류 ({error})") from error
        # 파일을 복사하고 id를 고치지 않은 실수를 막는다
        if definition.get("id") != path.stem:
            raise DefinitionError(f"{path.name}: 파일 이름과 id가 다름 (id = {definition.get('id')!r})")
        check_definition(definition)
        definitions.append(definition)
    if not definitions:
        raise DefinitionError(f"검사 정의 파일이 없음: {directory}")
    # 이어서 할 면담 검사(next_interview)가 실제로 있는지 확인한다
    interviews = {definition["id"] for definition in definitions if definition.get("interview") is True}
    for definition in definitions:
        missing = [target for target in next_interviews(definition) if target not in interviews]
        if missing:
            raise DefinitionError(f"{definition['id']}: 이어서 할 면담 검사가 없거나 면담형이 아님 {missing}")
    return definitions


def sync_builtin_assessments(db: Session, directory: Path = ASSESSMENTS_DIR) -> list[str]:
    """검사 정의대로 기본 제공 검사를 넣거나 고친다. 넣은 검사의 id를 돌려준다.

    파일을 모두 확인한 뒤에 DB를 고치고, 커밋은 호출한 쪽에서 한다.
    """
    definitions = read_definitions(directory)
    for definition in definitions:
        assessment = db.get(Assessment, definition["id"])
        if assessment is None:
            assessment = Assessment(id=definition["id"])
            db.add(assessment)
        elif assessment.owner_id is not None:  # 상담사가 등록한 검사를 덮어쓰지 않는다
            raise DefinitionError(f"{definition['id']}: 상담사가 등록한 검사와 id가 겹침")
        assessment.name = definition["name"]
        assessment.definition = definition
        assessment.version = definition["version"]
        assessment.visibility = "builtin"
        assessment.status = "active"
        # 파일에 true라고 적힌 검사만 사용 조건을 확인한 것으로 본다
        assessment.license_confirmed = definition.get("license_confirmed") is True
        assessment.license_note = definition.get("license_note")

    # 파일이 없어진 검사는 실시 기록이 있을 수 있어 지우지 않고 사용 중지로 바꾼다
    ids = [definition["id"] for definition in definitions]
    for assessment in db.query(Assessment).filter(Assessment.owner_id.is_(None), Assessment.id.not_in(ids)):
        assessment.status = "retired"
    db.flush()
    return ids
