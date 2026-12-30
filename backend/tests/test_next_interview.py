"""위기 응답 뒤에 이어서 할 면담 검사(crisis_rule.next_interview). 예시 검사로 테스트한다."""

import copy
import json
from datetime import timedelta

import pytest
from sample_interview import ASSESSMENTS_DIR

from app.core.clock import now_kst
from app.models import Assessment
from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.scoring import DefinitionError, check_definition, next_interview_of


def definition(name: str) -> dict:
    return json.loads((ASSESSMENTS_DIR / f"{name}.json").read_text(encoding="utf-8"))


def test_only_the_self_harm_items_point_to_the_interview():
    assert (next_interview_of(definition("phq_a"), 9), next_interview_of(definition("phq_9"), 9)) == (
        "sample_interview",
        "sample_interview",
    )
    assert next_interview_of(definition("phq_a"), 1) is None
    assert [
        next_interview_of(definition(name), no)
        for name, no in (("sample_interview", 3), ("sample_interview", 4), ("gad_7", 1))
    ] == [None, None, None]


def test_next_interview_must_be_another_test():
    for wrong in ("phq_a", " ", 3):
        changed = copy.deepcopy(definition("phq_a"))
        changed["crisis_rule"]["next_interview"] = wrong
        with pytest.raises(DefinitionError) as error:
            check_definition(changed)
        assert "다른 검사의 id여야 함" in str(error.value)


def test_next_interview_must_exist_and_be_an_interview_test(tmp_path):
    for path in ASSESSMENTS_DIR.glob("*.json"):
        (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert len(read_definitions(tmp_path)) == 6

    changed = definition("phq_9")
    changed["crisis_rule"]["next_interview"] = "gad_7"
    (tmp_path / "phq_9.json").write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(DefinitionError) as error:
        read_definitions(tmp_path)
    assert "phq_9: 이어서 할 면담 검사가 없거나 면담형이 아님 ['gad_7']" in str(error.value)

    changed["crisis_rule"]["next_interview"] = "sample_interview"
    (tmp_path / "phq_9.json").write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "sample_interview.json").unlink()
    with pytest.raises(DefinitionError) as error:
        read_definitions(tmp_path)
    assert "이어서 할 면담 검사가 없거나 면담형이 아님 ['sample_interview']" in str(error.value)


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def student_id_of(client, headers, code="2-1-07") -> int:
    return next(row["id"] for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def run(client, headers, assessment_id, answers, *, code="2-1-07", administered_on=None, submit=True) -> int:
    """종이 입력으로 답을 넣고 채점한다."""
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": "paper"}
    if administered_on is not None:
        body["administered_on"] = administered_on.isoformat()
    started = client.post("/api/runs", json=body, headers=headers)
    assert started.status_code == 201, started.text
    run_id = started.json()["id"]
    if definition(assessment_id).get("gate"):
        assert client.put(f"/api/runs/{run_id}/gate", json={"value": 1}, headers=headers).status_code == 204
    count = len(definition(assessment_id)["items"])
    for no in range(1, count + 1):
        value = answers.get(no, 0)
        answer = {"skipped": True} if value is None else {"value": value}
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json=answer, headers=headers).status_code == 204
    if submit:
        assert client.post(f"/api/runs/{run_id}/submit", headers=headers).status_code == 204
    return run_id


def alerts_of(client, headers, run_id) -> list[dict]:
    return client.get(f"/api/runs/{run_id}", headers=headers).json()["alerts"]


@pytest.mark.parametrize("assessment_id", ["phq_a", "phq_9"])
def test_crisis_answer_on_the_self_harm_item_offers_the_interview(client, login_as, assessment_id):
    me = login_as("test@school.kr")

    run_id = run(client, me, assessment_id, {9: 1})

    [alert] = alerts_of(client, me, run_id)
    assert (alert["item_no"], alert["level"]) == (9, "crisis")
    assert alert["next_interview"] == {
        "assessment_id": "sample_interview",
        "name": "예시 면담 검사",
        "run_id": None,
        "band_label": None,
        "administered_on": None,
    }


def test_the_interview_done_afterwards_is_reported(client, login_as):
    me = login_as("test@school.kr")
    today = now_kst().date()
    phq = run(client, me, "phq_a", {9: 2})

    run(client, me, "sample_interview", {1: 1, 2: 0, 3: 0, 4: 1}, administered_on=today - timedelta(days=1))
    run(client, me, "sample_interview", {1: 0, 2: 0, 3: 2, 4: 1}, code="2-3-11")
    run(client, me, "sample_interview", {1: 0, 2: 0, 3: 0, 4: 1}, submit=False)
    assert alerts_of(client, me, phq)[0]["next_interview"]["run_id"] is None

    first = run(client, me, "sample_interview", {1: 1, 2: 0, 3: 0, 4: 1})
    assert alerts_of(client, me, phq)[0]["next_interview"] == {
        "assessment_id": "sample_interview",
        "name": "예시 면담 검사",
        "run_id": first,
        "band_label": "낮은 위험",
        "administered_on": today.isoformat(),
    }

    second = run(client, me, "sample_interview", {1: 1, 2: 0, 3: 1, 4: 1})
    assert (
        alerts_of(client, me, phq)[0]["next_interview"]["run_id"],
        alerts_of(client, me, phq)[0]["next_interview"]["band_label"],
    ) == (second, "높은 위험")


def test_skipped_or_lowered_answers_do_not_offer_the_interview(client, login_as):
    me = login_as("test@school.kr")

    skipped = run(client, me, "phq_a", {9: None})
    [alert] = alerts_of(client, me, skipped)
    assert (alert["source"], alert["level"], alert["next_interview"]) == ("crisis_item_skipped", "check", None)

    lowered = run(client, me, "phq_a", {9: 1}, code="2-3-11", submit=False)
    assert client.put(f"/api/runs/{lowered}/answers/9", json={"value": 0}, headers=me).status_code == 204
    [alert] = alerts_of(client, me, lowered)
    assert (alert["level"], alert["answer_changed"], alert["next_interview"]) == ("check", True, None)


def test_no_interview_is_offered_when_the_interview_test_is_not_usable(client, login_as, db):
    me = login_as("test@school.kr")
    run_id = run(client, me, "phq_9", {9: 3})
    assert alerts_of(client, me, run_id)[0]["next_interview"] is not None

    db.get(Assessment, "sample_interview").status = "retired"
    db.commit()

    assert alerts_of(client, me, run_id)[0]["next_interview"] is None


def test_other_crisis_alerts_have_no_interview(client, login_as):
    me = login_as("test@school.kr")
    run_id = run(client, me, "sample_interview", {1: 0, 2: 0, 3: 2, 4: 0})

    alerts = alerts_of(client, me, run_id)
    assert [alert["item_no"] for alert in alerts] == [3, 4]
    assert all(alert["next_interview"] is None for alert in alerts)
