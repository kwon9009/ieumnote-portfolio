"""검사 실시 주소 시험 (2-4 ①: 시작하기 · 학생 화면용 문항 / ②: 문항마다 저장 · 위기 알림 · 제출)."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Query, sessionmaker

from app.models import Assessment, AssessmentRun, AuditLog, Counselor, RiskAlert
from app.routers import runs
from app.services.builtin_assessments import sync_builtin_assessments
from sample_interview import ASSESSMENTS_DIR  # 기본 제공 검사 다섯 가지와 시험용 예시 면담 검사

ALL_IDS = sorted(path.stem for path in ASSESSMENTS_DIR.glob("*.json"))

# 학생 화면용 문항에 나와도 되는 칸 이름 전부. 칸이 하나라도 늘면 시험이 실패한다 — 늘릴 땐 일부러 여기에 적게
# answers · skipped · note: 이미 저장한 답 (2-5 ②-b 이어서 하기). 고른 시각(at) · 바뀌기 전 답(history) · 점수는 넣지 않는다
FORM_KEYS = {"run_id", "instruction", "options", "value", "label", "items", "no", "text", "answers", "skipped", "note"}


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """테스트 DB에 기본 제공 검사를 올려 둔다 (seed와 같은 함수, 2-3)."""
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def load(assessment_id: str) -> dict:
    return json.loads((ASSESSMENTS_DIR / f"{assessment_id}.json").read_text(encoding="utf-8"))


def student_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 학생 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def start(client, headers, code="2-1-07", assessment_id="phq_a", mode="onscreen"):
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
    """내 학생(2-1-07)에게 PHQ-A를 시작 → 201. 시작 시각은 서버가 정한 한국 시간이고, 응답 · 점수는 아직 비어 있다."""
    me = login_as("test@school.kr")

    response = start(client, me)

    assert response.status_code == 201
    body = response.json()
    assert (body["student_id"], body["assessment_id"], body["mode"], body["finished_at"]) == (
        student_id_of(client, me, "2-1-07"), "phq_a", "onscreen", None)
    korea_now = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9)
    assert abs(datetime.fromisoformat(body["started_at"]) - korea_now) < timedelta(minutes=1)  # UTC로 넣었다면 9시간 차이
    run = db.get(AssessmentRun, body["id"])
    assert (run.responses, run.total_score, run.band_label, run.crisis_flag) == (None, None, None, False)


def test_start_for_others_or_missing_student_is_404(client, login_as):
    """남의 학생이든 없는 학생이든 똑같이 404 — 그런 학생이 있는지조차 알려 주지 않는다."""
    others_student = student_id_of(client, login_as("other@school.kr"), "1-1-02")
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
    definition = load(assessment_id)
    mode = "paper" if definition.get("administration") == ["paper"] else "onscreen"   # 종이(면담)만인 검사(PC-PTSD-5, F18-c)는 종이로 시작
    run_id = start(client, me, assessment_id=assessment_id, mode=mode).json()["id"]

    response = client.get(f"/api/runs/{run_id}/form", headers=me)

    assert response.status_code == 200
    form = response.json()
    # 정해 둔 칸 말고는 하나도 없다 (crisis_flag · scoring · bands · guidance · name ...). 처음 열면 저장한 답이 없어 답의 칸은 아직 없다
    # 문항만의 보기(options)와 덧붙여 적는 말의 물음(followup)은 그런 문항이 있는 검사에서만 나간다 (F23-a).
    # 위기 문항 표시와 채점 규칙은 그때도 나가지 않는다
    extra = {"followup", "values"} if any(item.get("followup") for item in definition["items"]) else set()
    if definition.get("gate"):  # 먼저 묻는 질문 (F23-e): 화면 실시와 종이 응답 입력에 모두 간다. 저장한 답(value)도 함께
        extra |= {"gate", "continue_values"}
    assert keys_in(form) == (FORM_KEYS - {"skipped", "note"}) | extra
    # 화면 실시의 학생 화면에는 학생에게 하는 말이 간다 (F23-e): 따로 적어 둔 검사(instruction_self)만 다르다
    shown = definition["instruction_self"] if mode == "onscreen" and "instruction_self" in definition else definition["instruction"]
    assert (form["run_id"], form["instruction"]) == (run_id, shown)
    assert form["options"] == [{"value": option["value"], "label": option["label"]} for option in definition["scale"]]
    assert form["items"] == [{"no": item["no"], "text": item["text"], **{key: item[key] for key in ("options", "followup") if key in item}} for item in definition["items"]]
    assert form["answers"] == []


def test_form_brings_back_saved_answers_without_times_or_history(client, login_as):
    """이미 저장한 답도 함께 온다 — 새로고침 · 뒤로 가기 뒤에 이어서 열려고 (2-5 ②-b).
    학생이 고른 것 그대로(보기 번호 · 건너뜀 · 한 줄)만, 문항 번호순. 고른 시각 · 바뀌기 전 답 · 점수는 오지 않는다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer(client, me, run_id, 9, 1)  # 위기 보기를 골랐다가
    answer(client, me, run_id, 9, 0)  # 낮춤 — DB엔 history와 알림이 남는다
    answer(client, me, run_id, 1, 1, note="요즘 재미가 없어요")
    skip(client, me, run_id, 2, note="말하기 싫어요")
    answer(client, me, run_id, 3, 2)

    form = client.get(f"/api/runs/{run_id}/form", headers=me).json()

    assert form["answers"] == [
        {"no": 1, "value": 1, "skipped": False, "note": "요즘 재미가 없어요"},
        {"no": 2, "value": None, "skipped": True, "note": "말하기 싫어요"},
        {"no": 3, "value": 2, "skipped": False, "note": None},
        {"no": 9, "value": 0, "skipped": False, "note": None},
    ]
    assert keys_in(form) == FORM_KEYS  # at · history · score · crisis 같은 칸은 없다


def test_form_of_others_or_missing_run_is_404(client, login_as):
    """남의 학생 검사든 없는 검사든 똑같이 404."""
    others_run = start(client, login_as("other@school.kr"), code="1-1-02").json()["id"]
    me = login_as("test@school.kr")

    others = client.get(f"/api/runs/{others_run}/form", headers=me)
    missing = client.get("/api/runs/9999/form", headers=me)

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json() == {"detail": "검사 기록을 찾을 수 없습니다."}


def test_form_requires_login(client):
    """로그인하지 않고 문항을 요청하면 401."""
    response = client.get("/api/runs/1/form")

    assert response.status_code == 401


# ── 문항마다 저장 · 위기 알림 (2-4 ②) ───────────────────────

def run_id_of(client, headers, assessment_id="phq_a"):
    """내 학생 2-1-07에게 검사를 시작하고 실시 번호를 돌려준다."""
    return start(client, headers, assessment_id=assessment_id).json()["id"]


def answer(client, headers, run_id, no, value, note=None):
    """문항 하나의 응답을 저장한다 (PUT)."""
    body = {"value": value} if note is None else {"value": value, "note": note}
    return client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=headers)


def answer_all(client, headers, run_id, values):
    """1번 문항부터 차례로 저장한다. answer_all(..., [0, 1, 2]) → 1번 0, 2번 1, 3번 2."""
    for no, value in enumerate(values, start=1):
        assert answer(client, headers, run_id, no, value).status_code == 204


def saved_run(db, run_id):
    """DB에 저장된 그대로의 검사 실시. 이 세션이 들고 있던 옛 값은 버리고 다시 읽는다."""
    db.expire_all()
    return db.get(AssessmentRun, run_id)


def alerts_of(db, run_id):
    db.expire_all()
    return db.query(RiskAlert).filter(RiskAlert.run_id == run_id).all()


def without_times(responses):
    """비교용: 고른 시각(at)은 매번 달라서 빼고 본다 (바뀌기 전 답의 시각도)."""
    def strip(entry):
        entry = {key: value for key, value in entry.items() if key != "at"}
        if "history" in entry:
            entry["history"] = [strip(old) for old in entry["history"]]
        return entry
    return [strip(entry) for entry in responses]


def korea_now():
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9)


def fail_to_alert(*args, **kwargs):
    raise RuntimeError("알림 저장이 실패한 상황을 흉내")


def test_answer_is_saved_with_note(client, login_as, db):
    """응답 하나를 저장 → 204(내용 없음). 덧붙인 한 줄도 앞뒤 공백을 떼고 같이 남는다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    response = answer(client, me, run_id, 3, 2, note="  새벽에 자주 깨요  ")

    assert (response.status_code, response.content) == (204, b"")
    [saved] = saved_run(db, run_id).responses
    assert without_times([saved]) == [{"no": 3, "value": 2, "note": "새벽에 자주 깨요"}]
    assert abs(datetime.fromisoformat(saved["at"]) - korea_now()) < timedelta(minutes=1)  # 고른 시각 — 한국 시간


def test_answering_again_replaces_and_keeps_order(client, login_as, db):
    """같은 문항을 다시 보내면 바꾸고(문항마다 한 줄), 바뀌기 전 답은 history에 남긴다. 순서가 섞여 와도 문항 번호순으로 저장."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    answer(client, me, run_id, 2, 3)
    answer(client, me, run_id, 1, 1)
    answer(client, me, run_id, 1, 0)  # 1번을 다시 — 정렬하지 않으면 [2번, 1번] 순서로 남는다

    assert without_times(saved_run(db, run_id).responses) == [
        {"no": 1, "value": 0, "history": [{"value": 1}]}, {"no": 2, "value": 3}]


def test_crisis_answer_alerts_the_counselor_at_once(client, login_as, db):
    """PHQ-A 9번에 '며칠 동안'(1) → 제출 전, 답한 그 순간에 알림 한 건 (시안 CrisisMoment). 아직 아무도 확인 안 함."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    answer(client, me, run_id, 9, 1)

    [alert] = alerts_of(db, run_id)
    run = saved_run(db, run_id)
    assert (alert.student_id, alert.item_no, alert.source, alert.detail) == (
        run.student_id, 9, "assessment_item", "PHQ-A 9번 문항 며칠 동안(1점)")
    assert abs(alert.created_at - korea_now()) < timedelta(minutes=1)  # 한국 시간 (UTC였다면 9시간 차이)
    assert (alert.acknowledged_by, alert.acknowledged_at) == (None, None)
    assert run.finished_at is None  # 아직 제출 전


def test_student_screen_gets_the_same_reply_either_way(client, login_as):
    """위기 응답이든 아니든 학생 화면이 받는 답은 똑같다 — 204, 내용 없음 (학생 화면 무반응 원칙)."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    normal = answer(client, me, run_id, 1, 1)
    crisis = answer(client, me, run_id, 9, 1)

    assert (normal.status_code, normal.content) == (crisis.status_code, crisis.content) == (204, b"")


def test_crisis_alert_is_made_once_and_never_removed(client, login_as, db):
    """같은 문항에 다시 답해도 알림은 한 건. 0(위기 아님)으로 바꿔도 지우지 않는다 — 위기 응답을 했다는 사실은 남아야 한다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    answer(client, me, run_id, 9, 1)
    answer(client, me, run_id, 9, 3)
    answer(client, me, run_id, 9, 0)

    assert len(alerts_of(db, run_id)) == 1
    assert without_times(saved_run(db, run_id).responses) == [{"no": 9, "value": 0, "history": [{"value": 1}, {"value": 3}]}]


@pytest.mark.parametrize(("assessment_id", "values"), [
    ("phq_a", [3, 3, 3, 3, 3, 3, 3, 3, 0]),  # 총점이 높아도 9번이 0이면 알림 없음 — 높은 점수는 구간으로 드러난다
    ("gad_7", [3, 3, 3, 3, 3, 3, 3]),        # GAD-7은 위기 규칙이 없다
])
def test_no_alert_without_a_crisis_answer(client, login_as, db, assessment_id, values):
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me, assessment_id)

    answer_all(client, me, run_id, values)

    assert alerts_of(db, run_id) == []


@pytest.mark.parametrize(("no", "body", "reason"), [
    (10, {"value": 0}, "검사에 없는 문항: 10"),
    (9, {"value": 4}, "9번 문항의 응답이 보기에 없음: 4"),   # 4는 '위기 기준 이상'이기도 하다 — 확인이 먼저라 알림도 없어야
    (9, {"value": -1}, "9번 문항의 응답이 보기에 없음: -1"),
    (9, {"value": "1"}, "value"),   # 글자 "1"
    (9, {"value": True}, "value"),  # true/false는 숫자로 치지 않는다
    (9, {"value": 1.5}, "value"),
    (9, {}, "body"),                # 고른 보기도 건너뛰기도 없음
    (9, {"value": 1, "skipped": True}, "body"),  # 둘 다 있음 — 무엇을 저장할지 알 수 없다
    (9, {"skipped": "true"}, "skipped"),         # 글자 "true"
    (10, {"skipped": True}, "검사에 없는 문항: 10"),
    (9, {"value": 1, "note": "가" * 201}, "note"),  # 한 줄은 200자까지
])
def test_invalid_answers_are_422_and_leave_nothing(client, login_as, db, no, body, reason):
    """잘못된 응답은 422 — 저장도, 알림도 없다. 채점 엔진이 거부한 경우엔 이유 문구, 모양이 틀린 경우엔 틀린 칸이 온다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    response = client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=me)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert reason in (detail if isinstance(detail, str) else detail[0]["loc"])
    assert saved_run(db, run_id).responses is None
    assert alerts_of(db, run_id) == []


def test_others_or_missing_run_cannot_be_answered_or_submitted(client, login_as, db):
    """남의 학생 검사든 없는 검사든, 저장과 제출 모두 똑같이 404. 남의 검사엔 아무것도 남지 않는다."""
    others_run = start(client, login_as("other@school.kr"), code="1-1-02").json()["id"]
    me = login_as("test@school.kr")

    for run_id in (others_run, 9999):
        saving = answer(client, me, run_id, 9, 1)
        submitting = client.post(f"/api/runs/{run_id}/submit", headers=me)
        assert saving.status_code == submitting.status_code == 404
        assert saving.json() == submitting.json() == {"detail": "검사 기록을 찾을 수 없습니다."}
    assert saved_run(db, others_run).responses is None
    assert alerts_of(db, others_run) == []


@pytest.mark.parametrize(("alert_function", "body"), [
    ("add_crisis_alert", {"value": 1}),    # 위기 응답
    ("add_skip_alert", {"skipped": True}),  # 위기 문항 건너뜀
])
def test_answer_and_alert_are_saved_together(client, login_as, db, monkeypatch, alert_function, body):
    """알림을 만들다 실패하면 응답도 저장되지 않는다 — 둘 다 되거나 둘 다 안 되거나 (한 번에 커밋)."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    monkeypatch.setattr(runs, alert_function, fail_to_alert)

    with pytest.raises(RuntimeError):
        client.put(f"/api/runs/{run_id}/answers/9", json=body, headers=me)

    assert saved_run(db, run_id).responses is None


# ── 제출 (2-4 ②) ─────────────────────────────────────

def test_submit_scores_and_finishes(client, login_as, db):
    """다 답하고 제출 → 204, 내용 없음. 점수 · 구간 · 위기 여부 · 제출 시각은 서버에만 남는다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0, 1, 2, 3, 0, 1, 2, 3, 0])  # 총점 12, 9번 0

    response = client.post(f"/api/runs/{run_id}/submit", headers=me)

    assert (response.status_code, response.content) == (204, b"")
    run = saved_run(db, run_id)
    assert (run.total_score, run.band_label, run.crisis_flag) == (12, "중간 수준", False)
    assert abs(run.finished_at - korea_now()) < timedelta(minutes=1)
    assert alerts_of(db, run_id) == []


def test_submit_with_crisis_answer_keeps_a_single_alert(client, login_as, db):
    """9번만 1점 → 총점 1(정상 수준)이어도 결과에 위기 표시. 저장할 때 알림이 이미 갔으니 제출해도 한 건 그대로."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0, 0, 0, 0, 0, 0, 0, 0, 1])

    client.post(f"/api/runs/{run_id}/submit", headers=me)

    run = saved_run(db, run_id)
    assert (run.total_score, run.band_label, run.crisis_flag) == (1, "정상 수준", True)
    assert len(alerts_of(db, run_id)) == 1


def test_submit_with_missing_answers_is_422(client, login_as, db):
    """빠진 문항이 있으면 채점하지 않고 422 — 어느 문항인지 알려 준다. 검사는 그대로 진행 중."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0, 0, 0, 0, 0, 0, 0, 0])  # 9번이 빠짐

    response = client.post(f"/api/runs/{run_id}/submit", headers=me)

    assert (response.status_code, response.json()) == (422, {"detail": "응답이 빠진 문항: 9번"})
    run = saved_run(db, run_id)
    assert (run.total_score, run.finished_at) == (None, None)


def test_after_submit_form_answers_and_submit_are_409(client, login_as):
    """제출한 검사는 문항을 다시 내주지 않고, 답을 고치거나 다시 제출할 수도 없다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0] * 9)
    client.post(f"/api/runs/{run_id}/submit", headers=me)

    for response in (
        client.get(f"/api/runs/{run_id}/form", headers=me),
        answer(client, me, run_id, 1, 3),
        client.post(f"/api/runs/{run_id}/submit", headers=me),
    ):
        assert (response.status_code, response.json()) == (409, {"detail": "이미 제출한 검사입니다."})


def put_answers_directly(db, run_id, values):
    """문항마다 저장(PUT)을 거치지 않고 응답을 DB에 바로 넣는다 — 안전망 시험용."""
    run = saved_run(db, run_id)
    run.responses = [{"no": no, "value": value} for no, value in enumerate(values, start=1)]
    db.commit()


def test_submit_makes_the_alert_if_saving_did_not(client, login_as, db):
    """안전망: 응답이 문항마다 저장을 거치지 않았더라도(다른 길로 들어온 응답), 제출 때 위기 알림을 만든다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    put_answers_directly(db, run_id, [0, 0, 0, 0, 0, 0, 0, 0, 2])

    client.post(f"/api/runs/{run_id}/submit", headers=me)

    [alert] = alerts_of(db, run_id)
    assert (alert.item_no, alert.detail) == (9, "PHQ-A 9번 문항 1주일 이상(2점)")


def test_submit_result_and_alert_are_saved_together(client, login_as, db, monkeypatch):
    """제출 때 알림을 만들다 실패하면 결과도 남지 않는다 — 채점은 저장됐는데 알림이 없는 상황이 최악이라서."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    put_answers_directly(db, run_id, [0, 0, 0, 0, 0, 0, 0, 0, 1])
    monkeypatch.setattr(runs, "add_crisis_alert", fail_to_alert)

    with pytest.raises(RuntimeError):
        client.post(f"/api/runs/{run_id}/submit", headers=me)

    run = saved_run(db, run_id)
    assert (run.total_score, run.crisis_flag, run.finished_at) == (None, False, None)


# ── 건너뛰기 · 답 바뀜 기록 (2-4 ②-b) ──────────────────────

def skip(client, headers, run_id, no, note=None):
    """문항 하나를 건너뛴다 (PUT {"skipped": true})."""
    body = {"skipped": True} if note is None else {"skipped": True, "note": note}
    return client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=headers)


def set_responses(db, run_id, responses):
    """저장 주소를 거치지 않고 응답을 DB에 바로 넣는다 — 시각이나 상태를 정해 두고 시험하려고."""
    run = saved_run(db, run_id)
    run.responses = responses
    db.commit()


def test_skip_is_saved_and_can_carry_a_note(client, login_as, db):
    """건너뛰기도 저장한다 — '아직 안 본 문항'(목록에 없음)과 구분된다. 건너뛰며 한 줄을 남길 수도 있다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    response = skip(client, me, run_id, 4, note="이 질문은 답하기 어려워요")

    assert (response.status_code, response.content) == (204, b"")
    assert without_times(saved_run(db, run_id).responses) == [{"no": 4, "skipped": True, "note": "이 질문은 답하기 어려워요"}]


def test_skipping_the_crisis_item_asks_for_a_check(client, login_as, db):
    """9번(위기 문항)을 건너뛰면 '확인 권장' 알림 — 그 질문을 피했다는 것도 신호다. 학생 쪽 답은 여전히 204."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    response = skip(client, me, run_id, 9)

    assert (response.status_code, response.content) == (204, b"")
    [alert] = alerts_of(db, run_id)
    assert (alert.item_no, alert.source, alert.detail) == (9, "crisis_item_skipped", "PHQ-A 9번 문항 무응답")


def test_skipping_other_items_alerts_nothing(client, login_as, db):
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    for no in range(1, 9):
        skip(client, me, run_id, no)

    assert alerts_of(db, run_id) == []


def test_skip_then_crisis_answer_adds_the_crisis_alert(client, login_as, db):
    """9번을 건너뛰었다가 돌아와 '며칠 동안'을 고르면 위기 알림이 따로 생긴다 — 두 사건 모두 남는다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    skip(client, me, run_id, 9)
    answer(client, me, run_id, 9, 1)

    assert [alert.source for alert in alerts_of(db, run_id)] == ["crisis_item_skipped", "assessment_item"]


def test_crisis_answer_then_skip_adds_nothing(client, login_as, db):
    """위기 응답을 했다가 건너뛰기로 바꾸면 알림을 더 쌓지 않는다 — 처음 알림이 남고, 바뀐 것은 기록(history)에 있다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    answer(client, me, run_id, 9, 2)
    skip(client, me, run_id, 9)

    assert [alert.source for alert in alerts_of(db, run_id)] == ["assessment_item"]
    assert without_times(saved_run(db, run_id).responses) == [{"no": 9, "skipped": True, "history": [{"value": 2}]}]


def test_changed_answer_keeps_the_old_one_with_its_time(client, login_as, db):
    """답을 바꾸면 새로 고른 시각이 붙고, 바뀌기 전 답은 그때 시각과 함께 history에 남는다 — 종이의 '지운 흔적'."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    set_responses(db, run_id, [{"no": 9, "value": 1, "at": "2026-10-21T09:00:00"}])

    answer(client, me, run_id, 9, 0)

    [saved] = saved_run(db, run_id).responses
    assert saved["history"] == [{"value": 1, "at": "2026-10-21T09:00:00"}]
    assert abs(datetime.fromisoformat(saved["at"]) - korea_now()) < timedelta(minutes=1)


def test_sending_the_same_answer_again_keeps_when_it_was_chosen(client, login_as, db):
    """같은 답을 다시 보내면(한 줄만 고친 경우 등) 고른 시각은 처음 그대로, 기록도 늘지 않고 한 줄만 바뀐다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    set_responses(db, run_id, [{"no": 2, "value": 1, "at": "2026-10-21T09:00:00"}])

    answer(client, me, run_id, 2, 1, note="잠이 안 와요")

    assert saved_run(db, run_id).responses == [{"no": 2, "value": 1, "at": "2026-10-21T09:00:00", "note": "잠이 안 와요"}]


@pytest.mark.parametrize(("assessment_id", "values", "skips", "total", "band"), [
    ("phq_a", [1, 1, 1, 1, 1, 1, 1, 1, 1], (9,), 9, "경미한 수준"),        # PHQ-A 1문항 → 환산 (8 × 9 ÷ 8)
    ("phq_a", [1, 1, 1, 1, 1, 1, 1, 1, 1], (7, 8, 9), None, None),        # PHQ-A 3문항 → 산출 불가 (APA판 규칙)
    ("gad_7", [1, 1, 1, 1, 1, 1, 1], (7,), None, None),                   # GAD-7은 규칙이 없어 1문항만 건너뛰어도 산출 불가
])
def test_submit_with_skips_follows_each_tests_missing_rule(client, login_as, db, assessment_id, values, skips, total, band):
    """건너뛴 문항이 있어도 제출은 된다. 총점은 검사마다 정의 파일의 무응답 규칙대로 — 환산하거나 비워 둔다(2-4 ②-c)."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me, assessment_id)
    for no, value in enumerate(values, start=1):
        response = skip(client, me, run_id, no) if no in skips else answer(client, me, run_id, no, value)
        assert response.status_code == 204

    response = client.post(f"/api/runs/{run_id}/submit", headers=me)

    assert (response.status_code, response.content) == (204, b"")
    run = saved_run(db, run_id)
    assert (run.total_score, run.band_label, run.crisis_flag) == (total, band, False)
    assert run.finished_at is not None


def test_submit_needs_every_item_answered_or_skipped(client, login_as, db):
    """건너뛴 것과 아직 안 본 것은 다르다 — 안 본 문항이 있으면 422, 검사는 그대로 진행 중."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0, 0, 0, 0, 0, 0, 0])
    skip(client, me, run_id, 8)

    response = client.post(f"/api/runs/{run_id}/submit", headers=me)

    assert (response.status_code, response.json()) == (422, {"detail": "응답이 빠진 문항: 9번"})
    assert saved_run(db, run_id).finished_at is None


def test_submit_makes_the_skip_alert_if_saving_did_not(client, login_as, db):
    """안전망: 건너뛴 위기 문항이 저장 단계를 거치지 않았어도 제출 때 '확인 권장' 알림을 만든다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    set_responses(db, run_id, [{"no": no, "value": 0} for no in range(1, 9)] + [{"no": 9, "skipped": True}])

    client.post(f"/api/runs/{run_id}/submit", headers=me)

    [alert] = alerts_of(db, run_id)
    assert (alert.item_no, alert.source) == (9, "crisis_item_skipped")


# ── 상담사용 결과 (2-4 ③) ──────────────────────────────

def result_of(client, headers, run_id):
    return client.get(f"/api/runs/{run_id}", headers=headers)


def view_logs(db):
    db.expire_all()
    return db.query(AuditLog).filter(AuditLog.action == "view_run").all()


def test_result_requires_login(client):
    assert client.get("/api/runs/1").status_code == 401


def test_result_of_others_or_missing_run_is_404_and_leaves_no_log(client, login_as, db):
    """남의 학생 검사든 없는 검사든 똑같이 404 — 열람 기록도 남지 않는다."""
    others_run = start(client, login_as("other@school.kr"), code="1-1-02").json()["id"]
    me = login_as("test@school.kr")

    others, missing = result_of(client, me, others_run), result_of(client, me, 9999)

    assert others.status_code == missing.status_code == 404
    assert others.json() == missing.json() == {"detail": "검사 기록을 찾을 수 없습니다."}
    assert view_logs(db) == []


def test_submitted_result_shows_scores_band_guidance_and_notes(client, login_as):
    """제출한 검사의 결과: 문항별 보기 이름 · 점수 · 한 줄, 총점 / 최고점, 구간과 상담사용 안내."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [0, 1, 2, 3, 0, 1, 2, 3])
    answer(client, me, run_id, 9, 0, note="그런 생각은 없어요")
    client.post(f"/api/runs/{run_id}/submit", headers=me)

    body = result_of(client, me, run_id).json()

    assert (body["student"]["display_code"], body["assessment"]["name"], body["mode"]) == ("2-1-07", "PHQ-A", "onscreen")
    a07 = next(row for row in client.get("/api/students", headers=me).json() if row["display_code"] == "2-1-07")
    assert body["student"]["case_id"] == a07["latest_case"]["id"]  # 머리의 학생 코드 → 케이스 링크 (4-4)
    assert (body["total_score"], body["max_score"], body["total_prorated"], body["band_label"]) == (12, 27, False, "중간 수준")
    assert body["band_guidance"] == "상담 개입 검토 (절단점 10 이상)"
    assert (body["crisis_flag"], body["alerts"]) == (False, [])
    item_4, item_9 = body["items"][3], body["items"][8]
    assert (item_4["status"], item_4["value"], item_4["label"], item_4["score"]) == ("answered", 3, "거의 매일", 3)
    assert (item_9["crisis_item"], item_9["note"], body["items"][0]["crisis_item"]) == (True, "그런 생각은 없어요", False)
    assert body["finished_at"] is not None


def test_result_marks_which_statement_of_a_group_counts(client, login_as):
    """CATS-2(F19-b): 1~7번과 9~12번에 '거의 항상'(3), 나머지 0 → 총점 24(9~12번 묶음은 3 하나만), 선별 양성.
    결과의 줄마다 묶음 이름(group)과 총점에 들어갔는가(counted)가 있어 화면이 9번엔 3, 10~12번엔 (3)으로 보여 준다.
    묶음 없는 줄은 답했으면 모두 들어가고, 묶음의 점수가 같으면 첫 줄이 들어간다(13번, 19번)."""
    me = login_as("test@school.kr")
    run_id = start(client, me, assessment_id="cats_2", mode="paper").json()["id"]
    answer_all(client, me, run_id, [3 if no <= 7 or 9 <= no <= 12 else 0 for no in range(1, 26)])
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204

    body = result_of(client, me, run_id).json()

    assert (body["total_score"], body["max_score"], body["band_label"]) == (24, 60, "선별 양성")
    rows = {item["no"]: (item["group"], item["score"], item["counted"]) for item in body["items"]}
    assert [rows[no] for no in (9, 10, 11, 12)] == [("9", 3, True), ("9", 3, False), ("9", 3, False), ("9", 3, False)]
    assert (rows[1], rows[8], rows[13], rows[14], rows[19], rows[20]) == (
        (None, 3, True), (None, 0, True), ("10", 0, True), ("10", 0, False), ("15", 0, True), ("15", 0, False))
    assert sum(item["score"] for item in body["items"] if item["counted"]) == body["total_score"]
    assert sum(item["counted"] for item in body["items"]) == 20


def test_crisis_alert_reads_as_crisis_until_the_answer_is_lowered(client, login_as):
    """9번 '며칠 동안' → 알림은 '위기'. 0으로 바꾸면 알림은 그대로 두되 '답 바뀜 · 확인 권장'으로 보이고, 바뀌기 전 답이 기록에 보인다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    answer(client, me, run_id, 9, 1)
    [alert] = result_of(client, me, run_id).json()["alerts"]
    assert (alert["item_no"], alert["level"], alert["answer_changed"], alert["detail"]) == (
        9, "crisis", False, "PHQ-A 9번 문항 며칠 동안(1점)")

    answer(client, me, run_id, 9, 0)
    body = result_of(client, me, run_id).json()
    [alert] = body["alerts"]
    assert (alert["level"], alert["answer_changed"]) == ("check", True)
    item_9 = body["items"][8]
    assert (item_9["value"], item_9["label"]) == (0, "전혀 없음")
    assert [(old["value"], old["label"], old["skipped"]) for old in item_9["history"]] == [(1, "며칠 동안", False)]


def test_skipped_crisis_item_reads_as_check_with_a_prorated_total(client, login_as):
    """9번을 건너뛰고 제출 → 알림은 '확인 권장', 9번은 건너뜀, 총점은 '환산'(8문항 응답)이라고 표시된다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer_all(client, me, run_id, [1, 1, 1, 1, 1, 1, 1, 1])
    skip(client, me, run_id, 9)
    client.post(f"/api/runs/{run_id}/submit", headers=me)

    body = result_of(client, me, run_id).json()

    [alert] = body["alerts"]
    assert (alert["source"], alert["level"], alert["answer_changed"]) == ("crisis_item_skipped", "check", False)
    item_9 = body["items"][8]
    assert (item_9["status"], item_9["value"], item_9["score"]) == ("skipped", None, None)
    assert (body["total_score"], body["total_prorated"], body["band_label"]) == (9, True, "경미한 수준")


def test_result_before_submit_shows_the_answers_so_far(client, login_as):
    """제출 전에도 볼 수 있다 — 지금까지의 답과 아직 안 본 문항, 총점은 비어 있음 (진행 중에 온 위기 알림을 확인할 때)."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer(client, me, run_id, 1, 2)

    body = result_of(client, me, run_id).json()

    assert (body["finished_at"], body["total_score"], body["band_label"], body["total_prorated"]) == (None, None, None, False)
    assert [item["status"] for item in body["items"]] == ["answered"] + ["unanswered"] * 8


def test_opening_a_result_leaves_an_audit_row(client, login_as, db):
    """결과를 열면 열람 기록이 한 줄 — 누가 · 어느 검사 실시를 (1-6과 같은 원칙)."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)

    result_of(client, me, run_id)

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    assert [(log.counselor_id, log.target_type, log.target_id) for log in view_logs(db)] == [(me_id, "run", run_id)]


# ── 학생별 검사 이력 (2-5 ③-b) ─────────────────────────────

def history_of(client, headers, code="2-1-07"):
    """그 학생의 검사 이력 (GET /api/students/{id}/runs)."""
    return client.get(f"/api/students/{student_id_of(client, headers, code)}/runs", headers=headers)


def list_logs(db):
    db.expire_all()
    return db.query(AuditLog).filter(AuditLog.action == "list_runs").all()


def test_history_requires_login(client):
    """로그인하지 않고 검사 이력을 요청하면 401."""
    assert client.get("/api/students/1/runs").status_code == 401


def test_history_of_others_or_missing_student_is_404_and_leaves_no_log(client, login_as, db):
    """남의 학생이든 없는 학생이든 똑같이 404 — 열람 기록도 남지 않는다."""
    others = student_id_of(client, login_as("other@school.kr"), "1-1-02")
    me = login_as("test@school.kr")

    responses = [client.get(f"/api/students/{student_id}/runs", headers=me) for student_id in (others, 9999)]

    assert [response.status_code for response in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "학생을 찾을 수 없습니다."}
    assert list_logs(db) == []


def test_history_is_newest_first_with_summaries(client, login_as):
    """최근에 시작한 것부터. 제출한 검사는 총점 · 구간, 제출 전 검사는 어디까지 했는지. 다른 학생의 검사는 섞이지 않는다."""
    me = login_as("test@school.kr")
    done = run_id_of(client, me)  # PHQ-A — 다 답하고 제출
    answer_all(client, me, done, [1, 2, 0, 0, 0, 0, 0, 0, 0])
    client.post(f"/api/runs/{done}/submit", headers=me)
    still_open = run_id_of(client, me, assessment_id="gad_7")  # GAD-7 — 두 문항만 답한 채
    answer_all(client, me, still_open, [3, 2])
    start(client, me, code="3-2-12")  # 다른 학생의 검사

    body = history_of(client, me).json()

    assert {key: body["student"][key] for key in ("id", "display_code", "name", "grade")} == {"id": student_id_of(client, me, "2-1-07"), "display_code": "2-1-07", "name": "강하루", "grade": 2}
    assert body["student"]["case_id"] is not None  # 최근 케이스 번호도 같이 (4-5) — 값은 test_student_runs_carry_latest_case_id에서
    assert [run["id"] for run in body["runs"]] == [still_open, done]
    latest, earlier = body["runs"]
    assert (latest["assessment"]["name"], latest["finished_at"], latest["total_score"]) == ("GAD-7", None, None)
    assert (latest["seen_count"], latest["item_count"]) == (2, 7)
    assert (earlier["assessment"]["name"], earlier["total_score"], earlier["max_score"], earlier["band_label"]) == ("PHQ-A", 3, 27, "정상 수준")
    assert (earlier["assessment"]["cutoff"], latest["assessment"]["cutoff"]) == (10, 10)  # 추이 그래프의 절단점 (4-3) — 정의 파일에서
    assert (earlier["total_prorated"], earlier["seen_count"], earlier["item_count"], earlier["mode"]) == (False, 9, 9, "onscreen")
    assert earlier["finished_at"] is not None


@pytest.mark.parametrize("steps, level, items", [
    ([("answer", 9, 2)], "crisis", [9]),  # 위기 응답이 그대로
    ([("answer", 9, 1), ("answer", 9, 0)], "check", [9]),  # 위기 답을 낮춤 → 확인 권장
    ([("skip", 9)], "check", [9]),  # 위기 문항을 건너뜀 → 확인 권장
    ([("skip", 9), ("answer", 9, 2)], "crisis", [9]),  # 확인 권장 + 위기 → 위기가 이긴다
    ([("answer", 1, 3)], None, []),  # 알림 없음
])
def test_history_shows_the_current_alert_state(client, login_as, steps, level, items):
    """알림은 결과 화면과 같은 기준의 '지금 상태'로: 위기 > 확인 권장 > 없음. 알림이 있는 문항 번호도 함께."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    for step in steps:
        if step[0] == "answer":
            answer(client, me, run_id, step[1], step[2])
        else:
            skip(client, me, run_id, step[1])

    [summary] = history_of(client, me).json()["runs"]

    assert (summary["alert_level"], summary["alert_items"]) == (level, items)


def test_history_marks_a_prorated_total(client, login_as):
    """건너뛴 문항이 있어 비례 환산한 총점이면 표시한다 — 결과 화면과 같은 계산."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    answer(client, me, run_id, 1, 1)
    skip(client, me, run_id, 2)
    for no in range(3, 9):
        answer(client, me, run_id, no, 1)
    answer(client, me, run_id, 9, 0)
    client.post(f"/api/runs/{run_id}/submit", headers=me)

    [summary] = history_of(client, me).json()["runs"]

    assert (summary["total_score"], summary["total_prorated"]) == (8, True)  # 답한 8문항 합 7 × 9 ÷ 8 = 7.875 → 8


def test_student_without_a_case_has_a_history_too(client, login_as):
    """케이스 없는 학생(2-3-11)도 이력이 있다 — 상담 없이 검사만 하는 학생 (2-5 ①-b)."""
    me = login_as("test@school.kr")
    before = history_of(client, me, "2-3-11").json()
    run_id = start(client, me, code="2-3-11").json()["id"]

    after = history_of(client, me, "2-3-11").json()

    assert (before["student"]["display_code"], before["runs"]) == ("2-3-11", [])
    assert [run["id"] for run in after["runs"]] == [run_id]


def test_opening_the_history_leaves_an_audit_row(client, login_as, db):
    """검사 이력을 열면 열람 기록 한 줄(list_runs, 대상은 학생) — 점수 요약도 민감정보."""
    me = login_as("test@school.kr")
    student_id = student_id_of(client, me, "2-1-07")

    client.get(f"/api/students/{student_id}/runs", headers=me)

    [log] = list_logs(db)
    assert (log.target_type, log.target_id) == ("student", student_id)


# ── 실시 방식 A — 종이 결과 입력 (2-6) ──────────────────────

@pytest.mark.parametrize("assessment_id, answers", [
    ("phq_a", [1, 2, 0, 3, 1, 0, 2, 1, 1]),  # 위기 문항(9번) 1점 포함
    ("phq_a", [1, "skip", 1, 1, 1, 1, 1, 1, 0]),  # 한 문항 빈칸 → 비례 환산
    ("gad_7", [3, 3, 2, 2, 1, 0, 1]),
    ("gad_7", [3, "skip", 2, 2, 1, 0, 1]),  # GAD-7은 빈칸이 있으면 총점 없음
])
def test_paper_and_onscreen_score_the_same(client, login_as, assessment_id, answers):
    """같은 응답이면 종이로 옮겨 적든(A) 화면에서 답하든(B) 총점 · 환산 · 구간 · 위기 여부 · 알림이 같다 — 같은 엔진 (P2 완료 기준 3)."""
    me = login_as("test@school.kr")
    outcomes = {}
    for mode in ("onscreen", "paper"):
        run_id = start(client, me, assessment_id=assessment_id, mode=mode).json()["id"]
        for no, value in enumerate(answers, start=1):
            if value == "skip":
                skip(client, me, run_id, no)
            else:
                answer(client, me, run_id, no, value)
        assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204
        body = result_of(client, me, run_id).json()
        assert body["mode"] == mode
        outcomes[mode] = (body["total_score"], body["total_prorated"], body["band_label"], body["crisis_flag"],
                          [(alert["item_no"], alert["source"], alert["level"]) for alert in body["alerts"]])

    assert outcomes["paper"] == outcomes["onscreen"]


# ── 실시일 (4-2-b): 종이 입력은 학생이 답한 날을 받는다 ───────────

def start_paper(client, headers, administered_on=None, code="2-1-07"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": "phq_a", "mode": "paper"}
    if administered_on is not None:
        body["administered_on"] = administered_on
    return client.post("/api/runs", json=body, headers=headers)


def test_paper_run_starts_on_the_administered_date(client, login_as):
    """종이 입력: 실시일을 보내면 그 날 00:00이 시작 시각(이력 · 추이의 날짜 기준), 안 보내면 오늘."""
    me = login_as("test@school.kr")

    given = start_paper(client, me, "2026-10-20")
    default = start_paper(client, me)

    assert (given.status_code, given.json()["started_at"]) == (201, "2026-10-20T00:00:00")
    assert default.json()["started_at"] == f"{korea_now().date().isoformat()}T00:00:00"
    assert given.json()["finished_at"] is None  # 입력(채점)한 시각은 제출 때 들어간다


def test_administered_date_is_not_in_the_future_and_only_for_paper(client, login_as):
    """오늘 이후의 실시일은 422. 2000년 전(연도 오타 0226)도 422 — 2000년 1월 1일은 된다. 화면 실시가 실시일을 보내도 422."""
    me = login_as("test@school.kr")
    tomorrow = (korea_now().date() + timedelta(days=1)).isoformat()

    future = start_paper(client, me, tomorrow)
    typo = start_paper(client, me, "0226-10-20")
    earliest = start_paper(client, me, "2000-01-01")
    onscreen = client.post("/api/runs", json={"student_id": student_id_of(client, me, "2-1-07"), "assessment_id": "phq_a",
                                              "mode": "onscreen", "administered_on": "2026-10-20"}, headers=me)

    assert (future.status_code, future.json()["detail"]) == (422, "실시일은 오늘 이후일 수 없습니다.")
    assert (typo.status_code, typo.json()["detail"]) == (422, "실시일의 연도를 확인해 주세요. (2000년 이후)")
    assert (earliest.status_code, earliest.json()["started_at"]) == (201, "2000-01-01T00:00:00")
    assert onscreen.status_code == 422


def test_history_orders_by_administered_date_then_by_creation(client, login_as):
    """이력은 실시일(날짜)순 — 같은 날이면 나중에 만든 것이 위. 오늘 종이 검사(00:00)를 오늘 화면 검사 뒤에 입력해도 맨 위에 선다."""
    me = login_as("test@school.kr")
    yesterday = (korea_now().date() - timedelta(days=1)).isoformat()
    yesterday_paper = start_paper(client, me, yesterday).json()["id"]
    screen = run_id_of(client, me)
    today_paper = start_paper(client, me).json()["id"]

    assert [run["id"] for run in history_of(client, me).json()["runs"]] == [today_paper, screen, yesterday_paper]


def test_paper_crisis_alert_says_when_the_paper_was_answered(client, login_as):
    """종이 입력의 위기 알림 글엔 실시일이 붙는다 — 알림 시각(입력한 때)과 학생이 답한 날의 시차가 보이게.
    해를 넘겨 입력하면 연도도 붙는다('12월 28일'만 있으면 앞으로 올 날처럼 읽힌다). 화면 실시엔 안 붙는다."""
    me = login_as("test@school.kr")
    last_year = korea_now().year - 1
    paper = start_paper(client, me, f"{korea_now().year}-10-20").json()["id"]
    old_paper = start_paper(client, me, f"{last_year}-12-28").json()["id"]
    screen = run_id_of(client, me)
    for run_id in (paper, old_paper, screen):
        answer(client, me, run_id, 9, 1)

    details = [result_of(client, me, run_id).json()["alerts"][0]["detail"] for run_id in (paper, old_paper, screen)]

    assert details == ["PHQ-A 9번 문항 며칠 동안(1점), 종이(실시 10월 20일)",
                       f"PHQ-A 9번 문항 며칠 동안(1점), 종이(실시 {last_year}년 12월 28일)",
                       "PHQ-A 9번 문항 며칠 동안(1점)"]


# ── 빈 실시 지우기 (4-2-c): 답이 하나도 저장되지 않은 실시만 ───────────

def delete_run(client, headers, run_id):
    return client.delete(f"/api/runs/{run_id}", headers=headers)


def delete_logs(db):
    """지운 기록(delete_run) — (무엇에, 어느 번호)."""
    db.expire_all()
    return [(log.target_type, log.target_id) for log in db.query(AuditLog).filter(AuditLog.action == "delete_run").all()]


def test_an_empty_run_can_be_deleted_and_leaves_an_audit_row(client, login_as, db):
    """답이 하나도 없는 실시는 종이든 화면이든 지울 수 있다 — 이력에서 사라지고(결과도 404), 지운 기록(delete_run)이 남는다."""
    me = login_as("test@school.kr")
    paper = start_paper(client, me).json()["id"]
    screen = run_id_of(client, me)
    kept = run_id_of(client, me, assessment_id="gad_7")

    statuses = [delete_run(client, me, run_id).status_code for run_id in (paper, screen)]

    assert statuses == [204, 204]
    assert [run["id"] for run in history_of(client, me).json()["runs"]] == [kept]
    assert client.get(f"/api/runs/{paper}", headers=me).status_code == 404
    assert delete_logs(db) == [("run", paper), ("run", screen)]


def test_a_run_with_a_saved_answer_or_already_submitted_is_kept(client, login_as, db):
    """답이 하나라도 저장됐으면 학생의 기록이라 409 — 건너뛴 답도 답이다(알림까지 생긴다). 제출한 검사도 409. 셋 다 그대로 남고 지운 기록도 없다."""
    me = login_as("test@school.kr")
    answered = run_id_of(client, me)
    answer(client, me, answered, 1, 0)
    skipped = run_id_of(client, me)
    assert client.put(f"/api/runs/{skipped}/answers/9", json={"skipped": True}, headers=me).status_code == 204  # 위기 문항 건너뜀 → 확인 권장 알림
    done = run_id_of(client, me)
    answer_all(client, me, done, [0, 0, 0, 0, 0, 0, 0, 0, 0])
    assert client.post(f"/api/runs/{done}/submit", headers=me).status_code == 204

    responses = [delete_run(client, me, run_id) for run_id in (answered, skipped, done)]

    assert [(response.status_code, response.json()["detail"]) for response in responses] == [
        (409, "답이 저장된 검사는 삭제할 수 없습니다. 이어서 입력하거나 그대로 두세요."),
        (409, "답이 저장된 검사는 삭제할 수 없습니다. 이어서 입력하거나 그대로 두세요."),
        (409, "이미 제출한 검사입니다."),
    ]
    assert sorted(run["id"] for run in history_of(client, me).json()["runs"]) == sorted([answered, skipped, done])
    assert delete_logs(db) == []


def test_a_run_with_an_alert_is_kept_even_without_answers(client, login_as, db):
    """알림이 붙은 실시는 답이 없어도 지우지 않는다 — 알림은 지우지 않는다(2-4 ②). (API로는 답 없이 알림이 생기지 않지만, 규칙은 서버가 지킨다.)"""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    db.add(RiskAlert(student_id=student_id_of(client, me, "2-1-07"), run_id=run_id, item_no=None, source="keyword", detail="시험용 알림"))
    db.commit()

    response = delete_run(client, me, run_id)

    assert response.status_code == 409
    assert saved_run(db, run_id) is not None
    assert delete_logs(db) == []


def test_deleting_someone_elses_or_missing_run_is_404_and_keeps_it(client, login_as, db):
    """남의 학생의 실시든 없는 번호든 똑같이 404 — 남의 빈 실시는 그대로 남고 지운 기록도 없다."""
    other = login_as("other@school.kr")
    theirs = start(client, other, code="1-1-02").json()["id"]
    me = login_as("test@school.kr")

    statuses = [delete_run(client, me, run_id).status_code for run_id in (theirs, 9999)]

    assert statuses == [404, 404]
    assert [run["id"] for run in history_of(client, other, code="1-1-02").json()["runs"]] == [theirs]
    assert delete_logs(db) == []


def test_a_deleted_run_number_is_not_reused(client, login_as, db):
    """지운 번호는 다시 쓰지 않는다(sqlite_autoincrement) — 지운 기록(delete_run) · 열람 기록의 번호가 나중에 만든 다른 실시를 가리키지 않게."""
    me = login_as("test@school.kr")
    deleted = run_id_of(client, me)
    assert delete_run(client, me, deleted).status_code == 204

    fresh = run_id_of(client, me)

    assert fresh > deleted
    assert delete_logs(db) == [("run", deleted)]


def test_an_answer_saved_just_before_the_delete_keeps_the_run(client, login_as, db, tmp_path, monkeypatch):
    """경쟁 상태: 상담사가 지우기를 눌러 서버가 '빈 실시'라고 확인한 직후, DELETE 문이 실행되기 직전에 학생 화면이 답을 저장하면 —
    지워지지 않고 409. 검사와 삭제가 SQL 한 문장이라 조회 시점의 상태가 그 사이 바뀌어도 안전하다."""
    me = login_as("test@school.kr")
    run_id = run_id_of(client, me)
    student_screen = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})  # 학생 화면 역할의 다른 연결
    answer_from_student = [{"no": 9, "value": 1, "at": "2026-10-23T10:00:00"}]
    original_delete = Query.delete

    def student_answers_first(query, *args, **kwargs):
        with sessionmaker(bind=student_screen)() as session:  # DELETE 문 직전에 끼어드는 다른 요청
            session.get(AssessmentRun, run_id).responses = answer_from_student
            session.commit()
        return original_delete(query, *args, **kwargs)

    monkeypatch.setattr(Query, "delete", student_answers_first)
    try:
        response = delete_run(client, me, run_id)
    finally:
        student_screen.dispose()

    assert (response.status_code, response.json()["detail"]) == (409, "답이 저장된 검사는 삭제할 수 없습니다. 이어서 입력하거나 그대로 두세요.")
    assert saved_run(db, run_id).responses == answer_from_student
    assert delete_logs(db) == []


# ── 학생 화면용 case_id (4-5) ───────────────────────────────
def test_student_runs_carry_latest_case_id(client, login_as):
    """학생별 검사 이력의 학생 정보에 가장 최근 케이스 번호가 실린다 — 케이스 없는 학생은 null (학생 화면이 어디로 갈지 정한다)."""
    me = login_as("test@school.kr")
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=me).json()}

    with_case = client.get(f"/api/students/{rows['2-1-07']['id']}/runs", headers=me).json()
    without = client.get(f"/api/students/{rows['2-3-11']['id']}/runs", headers=me).json()

    assert with_case["student"]["case_id"] == rows["2-1-07"]["latest_case"]["id"]
    assert without["student"]["case_id"] is None
