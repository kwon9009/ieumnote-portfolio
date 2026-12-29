"""기본 제공 검사 — data/assessments/*.json을 확인한 뒤 assessments 표에 올린다.

검사 2계층 중 '기본 제공' 쪽이다(owner_id 없음). 사용 조건은 정의 파일의 license_note.
seed가 부르고, 나중에 시연 서버도 같은 함수로 검사를 올린다 (가상 학생 데이터 없이 검사만).
다시 돌려도 안전하다: 이미 있으면 파일 내용으로 고치기만 하고, 같은 검사를 두 번 넣지 않는다.
"""
import json
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Assessment
from .scoring import DefinitionError, check_definition, next_interviews

ASSESSMENTS_DIR = Path(__file__).resolve().parents[2] / "data" / "assessments"  # backend/data/assessments


def read_definitions(directory: Path = ASSESSMENTS_DIR) -> list[dict]:
    """폴더의 정의 파일을 모두 읽고 하나씩 확인한다. 하나라도 틀리면 파일 이름과 함께 멈춘다."""
    definitions = []
    for path in sorted(directory.glob("*.json")):
        try:
            definition = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:  # 손으로 고치다 쉼표 하나 틀리는 실수가 가장 흔하다
            raise DefinitionError(f"{path.name}: JSON 형식 오류 ({error})") from error
        # 파일 이름 = id로 정해 두면 같은 id가 두 파일에 있을 수 없다 (파일을 복사하고 id를 안 고친 실수를 막음)
        if definition.get("id") != path.stem:
            raise DefinitionError(f"{path.name}: 파일 이름과 id가 다름 (id = {definition.get('id')!r})")
        check_definition(definition)  # 구간 빈틈 · 위기 표시 불일치 같은 실수를 여기서 막는다 (2-2)
        definitions.append(definition)
    if not definitions:
        raise DefinitionError(f"검사 정의 파일이 없음: {directory}")
    # 위기 응답 뒤에 이어서 할 면담 검사(F23-c)는 이 폴더에 있는 면담형 검사여야 한다. 파일 하나만 봐서는 알 수 없어 다 읽은 뒤에 본다
    interviews = {definition["id"] for definition in definitions if definition.get("interview") is True}
    for definition in definitions:
        missing = [target for target in next_interviews(definition) if target not in interviews]
        if missing:
            raise DefinitionError(f"{definition['id']}: 이어서 할 면담 검사가 없거나 면담형이 아님 {missing}")
    return definitions


def sync_builtin_assessments(db: Session, directory: Path = ASSESSMENTS_DIR) -> list[str]:
    """정의 파일대로 기본 제공 검사를 넣거나 고친다. 올린 검사 id 목록을 돌려준다.
    커밋은 부른 쪽이 한다 — 중간에 멈추면 커밋되지 않으므로 DB는 그대로다."""
    definitions = read_definitions(directory)  # 모든 파일을 확인한 뒤에야 DB를 건드린다
    for definition in definitions:
        assessment = db.get(Assessment, definition["id"])
        if assessment is None:
            assessment = Assessment(id=definition["id"])
            db.add(assessment)
        elif assessment.owner_id is not None:  # 상담사가 등록한 검사를 우리 파일로 덮으면 그 검사의 채점이 바뀐다
            raise DefinitionError(f"{definition['id']}: 상담사가 등록한 검사와 id가 겹침")
        assessment.name = definition["name"]
        assessment.definition = definition  # 파일 내용 전체 — 채점 엔진이 이걸 읽는다
        assessment.version = definition["version"]
        assessment.visibility = "builtin"
        assessment.status = "active"
        # 사용 조건 확인을 마쳤는가: 파일에 true라고 적혀 있을 때만. 사용 조건 기록의 '다음 할 일'을 마치면 true로
        assessment.license_confirmed = definition.get("license_confirmed") is True
        assessment.license_note = definition.get("license_note")

    # 파일이 없어진 기본 제공 검사는 지우지 않고 '사용 중지' — 이미 실시한 결과가 이 검사를 가리키고 있다
    ids = [definition["id"] for definition in definitions]
    for assessment in db.query(Assessment).filter(Assessment.owner_id.is_(None), Assessment.id.not_in(ids)):
        assessment.status = "retired"
    db.flush()
    return ids
