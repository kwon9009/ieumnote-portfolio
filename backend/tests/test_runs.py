"""검사 실시 주소 시험 (2-4 ①: 시작하기 · 학생 화면용 문항)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.models import Assessment, AssessmentRun, Counselor
from app.services.builtin_assessments import ASSESSMENTS_DIR, sync_builtin_assessments

ALL_IDS = sorted(path.stem for path in ASSESSMENTS_DIR.glob("*.json"))

# 학생 화면용 문항에 나와도 되는 칸 이름 전부. 칸이 하나라도 늘면 시험이 실패한다 — 늘릴 땐 일부러 여기에 적게
FORM_KEYS = {"run_id", "instruction", "options", "value", "label", "items", "no", "text"}


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """테스트 DB에 기본 제공 검사를 올려 둔다 (seed와 같은 함수, 2-3)."""
    sync_builtin_assessments(db)
    db.commit()


def load(assessment_id: str) -> dict:
    return json.loads((ASSESSMENTS_DIR / f"{assessment_id}.json").read_text(encoding="utf-8"))


def student_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 학생 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def start(client, headers, code="중2-A-07", assessment_id="phq_a", mode="onscreen"):
    """검사 시작 요청을 보내고 응답을 돌려준다."""
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": mode}
    return client.post("/api/runs", json=body, headers=headers)


def keys_in(value) -> set[str]:
    """JSON 안의 칸 이름 전부 (목록 · 묶음 안쪽까지)."""
    if isinstance(value, dict):
        return set(value).union(*(keys_in(inner) for inner in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_in(inner) for inner in value))
    return set()


# ── 시작하기 ─────────────────────────────────────────────

def test_start_requires_login(client):
    """로그인하지 않고 검사를 시작하면 401."""
    response = client.post("/api/runs", json={"student_id": 1, "assessment_id": "phq_a", "mode": "onscreen"})

    assert response.status_code == 401


def test_start_run_for_my_student(client, login_as, db):
    """내 학생(중2-A-07)에게 PHQ-A를 시작 → 201. 시작 시각은 서버가 정한 한국 시간이고, 응답 · 점수는 아직 비어 있다."""
    me = login_as("test@school.kr")

    response = start(client, me)

    assert response.status_code == 201
    body = response.json()
    assert (body["student_id"], body["assessment_id"], body["mode"], body["finished_at"]) == (
        student_id_of(client, me, "중2-A-07"), "phq_a", "onscreen", None)
    korea_now = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9)
    assert abs(datetime.fromisoformat(body["started_at"]) - korea_now) < timedelta(minutes=1)  # UTC로 넣었다면 9시간 차이
    run = db.get(AssessmentRun, body["id"])
    assert (run.responses, run.total_score, run.band_label, run.crisis_flag) == (None, None, None, False)


def test_start_for_others_or_missing_student_is_404(client, login_as):
    """남의 학생이든 없는 학생이든 똑같이 404 — 그런 학생이 있는지조차 알려 주지 않는다."""
    others_student = student_id_of(client, login_as("other@school.kr"), "중1-A-02")
    me = login_as("test@school.kr")

    others = client.post("/api/runs", json={"student_id": others_student, "assessment_id": "phq_a", "mode": "onscreen"}, headers=me)
    missing = client.post("/api/runs", json={"student_id": 9999, "assessment_id": "phq_a", "mode": "onscreen"}, headers=me)

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json() == {"detail": "학생을 찾을 수 없습니다."}


def test_only_usable_assessments_can_be_started(client, login_as, db):
    """시작할 수 있는 검사: 사용 중인 기본 제공 검사, 또는 내가 등록한 검사. 나머지는 모두 같은 404."""
    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    other_id = db.query(Counselor).filter(Counselor.email == "other@school.kr").one().id
    db.add_all([
        Assessment(id="my_scale", name="내가 등록한 검사", definition={}, version="1", owner_id=me_id, visibility="private"),
        Assessment(id="others_scale", name="남이 등록한 검사", definition={}, version="1", owner_id=other_id, visibility="private"),
    ])
    db.get(Assessment, "gad_7").status = "retired"
    db.commit()
    me = login_as("test@school.kr")

    assert start(client, me, assessment_id="phq_a").status_code == 201
    assert start(client, me, assessment_id="my_scale").status_code == 201
    for unusable in ("gad_7", "others_scale", "no_such_test"):  # 사용 중지 · 남이 등록한 검사 · 없는 검사
        response = start(client, me, assessment_id=unusable)
        assert (response.status_code, response.json()) == (404, {"detail": "사용할 수 있는 검사가 아닙니다."})


@pytest.mark.parametrize("mode", ["chat", "form", "", "ONSCREEN"])
def test_unknown_mode_is_422(client, login_as, mode):
    """실시 방식은 paper · onscreen · class 중 하나 (결정 5). 옛 값(form · chat), 빈 값, 대문자도 422."""
    response = start(client, login_as("test@school.kr"), mode=mode)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "mode"]


# ── 학생 화면용 문항 ───────────────────────────────────────

@pytest.mark.parametrize("assessment_id", ALL_IDS)
def test_form_has_only_instruction_options_and_items(client, login_as, assessment_id):
    """학생 화면용 문항: 안내문 · 보기 · 문항(번호와 글)만. 검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시는 없다."""
    me = login_as("test@school.kr")
    run_id = start(client, me, assessment_id=assessment_id).json()["id"]
    definition = load(assessment_id)

    response = client.get(f"/api/runs/{run_id}/form", headers=me)

    assert response.status_code == 200
    form = response.json()
    assert keys_in(form) == FORM_KEYS  # 정해 둔 칸 말고는 하나도 없다 (crisis_flag · scoring · bands · guidance · name ...)
    assert (form["run_id"], form["instruction"]) == (run_id, definition["instruction"])
    assert form["options"] == [{"value": option["value"], "label": option["label"]} for option in definition["scale"]]
    assert form["items"] == [{"no": item["no"], "text": item["text"]} for item in definition["items"]]


def test_form_of_others_or_missing_run_is_404(client, login_as):
    """남의 학생 검사든 없는 검사든 똑같이 404."""
    others_run = start(client, login_as("other@school.kr"), code="중1-A-02").json()["id"]
    me = login_as("test@school.kr")

    others = client.get(f"/api/runs/{others_run}/form", headers=me)
    missing = client.get("/api/runs/9999/form", headers=me)

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json() == {"detail": "검사 기록을 찾을 수 없습니다."}


def test_form_requires_login(client):
    """로그인하지 않고 문항을 요청하면 401."""
    response = client.get("/api/runs/1/form")

    assert response.status_code == 401
