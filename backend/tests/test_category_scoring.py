"""점수를 더하지 않고 위험 구분을 정하는 검사(scoring.type이 category). 예시 검사로 테스트한다."""

import copy
import json

import pytest
from sample_interview import ASSESSMENTS_DIR

from app.core.clock import now_kst
from app.models import AssessmentRun, RiskAlert
from app.services.builtin_assessments import sync_builtin_assessments
from app.services.paper import SheetError, interview_sheet
from app.services.scoring import (
    DefinitionError,
    InvalidResponses,
    check_answer,
    check_definition,
    is_crisis_answer,
    options_of,
    score,
    scoring_method,
)

NO, YES = 0, 1
NOT_AT_ALL, SOMEWHAT, VERY = 0, 1, 2
STOPPED = "해당 없다고 답함"


def sample() -> dict:
    return json.loads((ASSESSMENTS_DIR / "sample_interview.json").read_text(encoding="utf-8"))


def responses(past, plan, probability, preventive) -> list[dict]:
    """먼저 묻는 질문(번호 0)에 '예'로 답하고 네 문항에 답한 응답. None은 건너뜀."""
    return [{"no": 0, "value": YES}] + [
        {"no": no, "skipped": True} if value is None else {"no": no, "value": value}
        for no, value in enumerate([past, plan, probability, preventive], start=1)
    ]


@pytest.mark.parametrize(
    ("answers", "label", "crisis_items"),
    [
        ((NO, NO, NOT_AT_ALL, YES), "최소 위험", []),
        ((YES, NO, NOT_AT_ALL, YES), "낮은 위험", []),
        ((NO, YES, NOT_AT_ALL, YES), "낮은 위험", []),
        ((YES, YES, NOT_AT_ALL, YES), "낮은 위험", []),
        ((NO, NO, SOMEWHAT, YES), "높은 위험", [3]),
        ((NO, NO, VERY, YES), "높은 위험", [3]),
        ((NO, NO, NOT_AT_ALL, NO), "높은 위험", [4]),
        ((YES, YES, VERY, NO), "높은 위험", [3, 4]),
    ],
)
def test_risk_category_follows_the_answer_combination(answers, label, crisis_items):
    result = score(sample(), responses(*answers))

    assert (result.band_label, result.crisis_items, result.crisis) == (label, crisis_items, bool(crisis_items))
    assert (result.total, result.prorated, result.item_scores) == (None, False, {})
    assert result.band_guidance


@pytest.mark.parametrize(
    ("answers", "label"),
    [
        ((NO, None, NOT_AT_ALL, YES), None),
        ((YES, None, NOT_AT_ALL, YES), "낮은 위험"),
        ((NO, NO, None, YES), None),
        ((NO, NO, NOT_AT_ALL, None), None),
        ((None, None, SOMEWHAT, None), "높은 위험"),
        ((None, None, None, None), None),
    ],
)
def test_unanswered_items_never_lower_the_category(answers, label):
    result = score(sample(), responses(*answers))

    assert result.band_label == label
    assert result.skipped_items == [no for no, value in enumerate(answers, start=1) if value is None]


def test_items_can_have_their_own_options():
    definition = sample()

    assert scoring_method(definition) == "category"
    assert [option["label"] for option in options_of(definition, 3)] == ["전혀 없다", "어느 정도 있다", "매우 높다"]
    assert [option["label"] for option in options_of(definition, 1)] == ["아니요", "예"]
    check_answer(definition, 3, VERY)
    with pytest.raises(InvalidResponses):
        check_answer(definition, 1, 2)
    with pytest.raises(InvalidResponses):
        score(
            definition,
            [
                {"no": 0, "value": 1},
                {"no": 1, "value": 2},
                {"no": 2, "value": 0},
                {"no": 3, "value": 0},
                {"no": 4, "value": 1},
            ],
        )


def test_crisis_rule_by_value_list():
    definition = sample()

    assert [is_crisis_answer(definition, 4, value) for value in (NO, YES)] == [True, False]
    assert [is_crisis_answer(definition, 3, value) for value in (NOT_AT_ALL, SOMEWHAT, VERY)] == [False, True, True]
    assert not any(is_crisis_answer(definition, no, YES) for no in (1, 2))


def broken(change) -> str:
    """정의를 고쳤을 때 나오는 오류 문구."""
    definition = copy.deepcopy(sample())
    change(definition)
    with pytest.raises(DefinitionError) as error:
        check_definition(definition)
    return str(error.value)


def test_category_definition_is_checked():
    check_definition(sample())

    assert "마지막 위험 구분에는 조건" in broken(
        lambda d: d["scoring"]["categories"][-1].update({"any": [{"item_no": 1, "values": [1]}]})
    )
    assert "조건(any)이 없음" in broken(lambda d: d["scoring"]["categories"][0].pop("any"))
    assert "문항이 검사에 없음" in broken(
        lambda d: d["scoring"]["categories"][0]["any"].append({"item_no": 9, "values": [1]})
    )
    assert "보기에 없음" in broken(lambda d: d["scoring"]["categories"][1]["any"][0].update({"values": [2]}))
    assert "이름은 비어 있지 않고 서로 달라야" in broken(
        lambda d: d["scoring"]["categories"][1].update({"label": "높은 위험"})
    )
    assert "둘 이상이어야" in broken(lambda d: d["scoring"].update({"categories": d["scoring"]["categories"][-1:]}))
    assert "bands를 두지 않음" in broken(lambda d: d["scoring"].update({"bands": [{"min": 0, "max": 1, "label": "x"}]}))
    assert "비례 환산" in broken(
        lambda d: d["scoring"].update(
            {"missing_rule": {"method": "prorate", "max_missing": 1, "rounding": "half_up", "source": "x"}}
        )
    )
    assert "참 또는 거짓이어야" in broken(lambda d: d.update({"supervised": "yes"}))
    assert "학생에게 보이는 안내문" in broken(lambda d: d.update({"instruction_self": 3}))
    assert "위기 규칙의 값이 4번 문항의 보기에 없음" in broken(lambda d: d["crisis_rule"][1].update({"values": [5]}))
    assert "함께 둘 수 없음" in broken(lambda d: d["crisis_rule"][1].update({"min_response": 0}))
    assert "덧붙이는 말" in broken(lambda d: d["items"][1]["followup"].update({"values": [7]}))
    assert "3번 문항의 보기는" in broken(lambda d: d["items"][2].update({"options": [{"value": 0, "label": "하나뿐"}]}))


def test_own_options_need_category_scoring():
    definition = {
        "id": "x",
        "administration": ["paper"],
        "scale": [{"value": 0, "label": "아니요"}, {"value": 1, "label": "예"}],
        "items": [
            {
                "no": 1,
                "text": "가",
                "crisis_flag": False,
                "options": [{"value": 0, "label": "a"}, {"value": 1, "label": "b"}, {"value": 2, "label": "c"}],
            }
        ],
        "scoring": {"method": "sum", "min_score": 0, "max_score": 1, "bands": [{"min": 0, "max": 1, "label": "전부"}]},
        "crisis_rule": None,
    }
    with pytest.raises(DefinitionError) as error:
        check_definition(definition)
    assert "위험 구분 채점(category)만" in str(error.value)


def test_interview_sheet_carries_the_first_question_and_each_items_options():
    sheet = interview_sheet(sample())

    assert [(item["no"], [option["label"] for option in item["options"]]) for item in sheet["items"]] == [
        (1, ["아니요", "예"]),
        (2, ["아니요", "예"]),
        (3, ["전혀 없다", "어느 정도 있다", "매우 높다"]),
        (4, ["아니요", "예"]),
    ]
    asked = {
        (item["no"], option["label"]): option["followup"]
        for item in sheet["items"]
        for option in item["options"]
        if option["followup"]
    }
    assert asked == {(2, "예"): "무엇을 생각했습니까?", (4, "예"): "무엇입니까?"}
    assert (sheet["title"], sheet["gate"], sheet["gate_options"]) == (
        "예시 면담 검사 검사지",
        "예시 질문: 이어서 물어볼 일이 있습니까?",
        ["아니요", "예"],
    )
    assert sheet["gate"] == sample()["gate"]["text"]
    assert sheet["gate_note"].startswith("위 질문에 '예'라고 답한 경우에만")
    assert set(sheet) == {"assessment_id", "title", "gate", "gate_options", "gate_note", "items", "source"}
    assert all(set(option) == {"label", "followup"} for item in sheet["items"] for option in item["options"])
    assert "시험용으로 지어낸 검사" in sheet["source"]

    with pytest.raises(SheetError):
        interview_sheet(json.loads((ASSESSMENTS_DIR / "gad_7.json").read_text(encoding="utf-8")))


def test_interview_sheet_and_first_question_definitions_are_checked():
    assert "면담형(interview)이고" in broken(lambda d: d.update({"interview": False}))
    assert "면담형(interview)이고" in broken(lambda d: d.pop("gate"))
    assert "비어 있는 글이 있음: ['gate_note']" in broken(lambda d: d["interview_sheet"].update({"gate_note": " "}))
    assert "비어 있는 글이 있음: ['title']" in broken(lambda d: d["interview_sheet"].pop("title"))
    assert "글 묶음이어야" in broken(lambda d: d.update({"interview_sheet": "검사지"}))
    assert "먼저 묻는 질문(gate)" in broken(lambda d: d["gate"].update({"text": " "}))
    assert "먼저 묻는 질문(gate)" in broken(lambda d: d["gate"].update({"continue_values": []}))
    assert "먼저 묻는 질문(gate)" in broken(lambda d: d["gate"].update({"continue_values": [0, 1]}))
    assert "먼저 묻는 질문(gate)" in broken(lambda d: d["gate"].update({"continue_values": [5]}))
    assert "stop에는" in broken(lambda d: d["gate"].pop("stop"))
    assert "stop에는" in broken(lambda d: d["gate"]["stop"].update({"label": "높은 위험"}))
    assert "상담사 옆에서만 실시하는(supervised) 검사에만" in broken(lambda d: d.update({"supervised": False}))


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def start(client, headers, mode="paper", code="2-1-07"):
    rows = client.get("/api/students", headers=headers).json()
    student_id = next(row["id"] for row in rows if row["display_code"] == code)
    return client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "sample_interview", "mode": mode}, headers=headers
    ), student_id


def enter(client, headers, run_id, answers, notes=None):
    assert client.put(f"/api/runs/{run_id}/gate", json={"value": YES}, headers=headers).status_code == 204
    for no, value in enumerate(answers, start=1):
        body = {"skipped": True} if value is None else {"value": value, "note": (notes or {}).get(no, "")}
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=headers).status_code == 204
    return client.post(f"/api/runs/{run_id}/submit", headers=headers)


def test_interview_is_given_beside_the_counselor_and_the_form_carries_item_options(client, login_as):
    me = login_as("test@school.kr")

    listed = {row["id"]: row for row in client.get("/api/assessments", headers=me).json()}["sample_interview"]
    assert (
        listed["modes"],
        listed["printable"],
        listed["has_crisis_item"],
        listed["item_count"],
        listed["interview"],
    ) == (["onscreen", "paper"], False, True, 4, True)
    assert listed["supervised"] is True
    assert [row["id"] for row in client.get("/api/assessments", headers=me).json() if row["supervised"]] == [
        "sample_interview"
    ]
    assert listed["interview_sheet"] is True
    assert "시험용으로 지어낸 검사" in listed["source"]

    paper, _ = start(client, me)
    form = client.get(f"/api/runs/{paper.json()['id']}/form", headers=me).json()
    by_no = {item["no"]: item for item in form["items"]}
    assert [option["label"] for option in form["options"]] == ["아니요", "예"]
    assert [option["label"] for option in by_no[3]["options"]] == ["전혀 없다", "어느 정도 있다", "매우 높다"]
    assert "options" not in by_no[1]
    assert "followup" not in by_no[1]
    assert (by_no[2]["followup"], by_no[4]["followup"]) == (
        {"values": [1], "label": "무엇을 생각했습니까?"},
        {"values": [1], "label": "무엇입니까?"},
    )


def test_interview_sheet_endpoint(client, login_as):
    me = login_as("test@school.kr")

    response = client.get("/api/assessments/sample_interview/interview-sheet", headers=me)
    assert response.status_code == 200
    sheet = response.json()
    assert (sheet["assessment_id"], sheet["title"], len(sheet["items"])) == (
        "sample_interview",
        "예시 면담 검사 검사지",
        4,
    )
    assert sheet["items"][3]["options"] == [
        {"label": "아니요", "followup": None},
        {"label": "예", "followup": "무엇입니까?"},
    ]
    assert sheet["gate_note"]
    assert sheet["gate"] == "예시 질문: 이어서 물어볼 일이 있습니까?"

    missing = client.get("/api/assessments/gad_7/interview-sheet", headers=me)
    assert (missing.status_code, missing.json()["detail"]) == (404, "인쇄용 검사지가 없는 검사입니다.")
    assert client.get("/api/assessments/nope/interview-sheet", headers=me).status_code == 404
    assert client.get("/api/assessments/sample_interview/interview-sheet").status_code == 401
    assert client.get("/api/assessments/sample_interview/sheet", headers=me).status_code == 404


def test_category_result_has_a_risk_category_and_no_total(client, login_as, db):
    me = login_as("test@school.kr")
    started, student_id = start(client, me)
    run_id = started.json()["id"]

    submitted = enter(client, me, run_id, (YES, YES, SOMEWHAT, NO), notes={2: "예시로 적은 말", 4: ""})
    assert submitted.status_code == 204

    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (detail["total_score"], detail["max_score"], detail["total_prorated"]) == (None, None, False)
    assert (detail["band_label"], detail["crisis_flag"], detail["assessment"]["scoring"]) == (
        "높은 위험",
        True,
        "category",
    )
    assert "상담사가 바로 확인합니다" in detail["band_guidance"]
    assert "지어낸 구분입니다" in detail["cutoff_note"]
    assert "시험용으로 지어낸 검사" in detail["assessment"]["source"]
    items = {item["no"]: item for item in detail["items"]}
    assert [items[no]["label"] for no in (1, 2, 3, 4)] == ["예", "예", "어느 정도 있다", "아니요"]
    assert all(item["score"] is None and item["counted"] is False for item in detail["items"])
    assert [items[no]["risk"] for no in (1, 2, 3, 4)] == [True, True, True, True]
    assert items[2]["note"] == "예시로 적은 말"
    assert [items[no]["crisis_item"] for no in (1, 2, 3, 4)] == [
        False,
        False,
        True,
        True,
    ]
    # 점수가 없는 검사라 알림에 점수를 붙이지 않는다
    alerts = db.query(RiskAlert).filter(RiskAlert.run_id == run_id).order_by(RiskAlert.item_no).all()
    assert [(alert.item_no, alert.source) for alert in alerts] == [(3, "assessment_item"), (4, "assessment_item")]
    assert alerts[0].detail.startswith("예시 면담 검사 3번 문항 어느 정도 있다, 종이(실시 ")
    assert "점)" not in alerts[0].detail
    assert alerts[1].detail.startswith("예시 면담 검사 4번 문항 아니요, 종이(실시 ")
    assert [alert["level"] for alert in detail["alerts"]] == ["crisis", "crisis"]

    history = client.get(f"/api/students/{student_id}/runs", headers=me).json()["runs"]
    row = next(row for row in history if row["id"] == run_id)
    assert (
        row["total_score"],
        row["max_score"],
        row["band_label"],
        row["assessment"]["scoring"],
        row["alert_level"],
    ) == (None, None, "높은 위험", "category", "crisis")


def test_lower_risk_has_no_alert_and_unanswered_gives_no_category(client, login_as, db):
    me = login_as("test@school.kr")
    started, _ = start(client, me)
    assert enter(client, me, started.json()["id"], (YES, NO, NOT_AT_ALL, YES)).status_code == 204
    lower = client.get(f"/api/runs/{started.json()['id']}", headers=me).json()
    assert (lower["band_label"], lower["crisis_flag"], lower["alerts"]) == ("낮은 위험", False, [])
    assert [item["risk"] for item in lower["items"]] == [True, False, False, False]

    again, _ = start(client, me, code="2-3-11")
    assert enter(client, me, again.json()["id"], (NO, NO, None, YES)).status_code == 204
    unknown = client.get(f"/api/runs/{again.json()['id']}", headers=me).json()
    assert (unknown["band_label"], unknown["band_guidance"], unknown["total_score"]) == (None, None, None)
    assert [(alert["item_no"], alert["level"]) for alert in unknown["alerts"]] == [(3, "check")]


def test_results_export_lists_the_category_without_a_total(client, login_as):
    me = login_as("test@school.kr")
    started, _ = start(client, me)
    assert enter(client, me, started.json()["id"], (NO, NO, NOT_AT_ALL, YES)).status_code == 204

    today = started.json()["started_at"][:10]
    rows = client.get(f"/api/exports/results?start={today}&end={today}", headers=me).json()["rows"]
    row = next(row for row in rows if row["assessment_name"] == "예시 면담 검사")
    assert (row["total_score"], row["band_label"], row["crisis"]) == (None, "최소 위험", False)


def test_first_question_no_is_a_result_without_a_category():
    result = score(sample(), [{"no": 0, "value": NO}])

    assert (result.band_label, result.total, result.crisis, result.crisis_items, result.skipped_items) == (
        STOPPED,
        None,
        False,
        [],
        [],
    )
    assert "네 문항은 묻지 않았습니다" in result.band_guidance
    assert STOPPED not in [category["label"] for category in sample()["scoring"]["categories"]]

    # 답을 바꾸기 전에 저장한 응답이 남아 있어도 구분하지 않는다
    changed = score(sample(), [{"no": 0, "value": NO}, {"no": 1, "value": YES}, {"no": 3, "value": VERY}])
    assert (changed.band_label, changed.crisis, changed.crisis_items) == (STOPPED, True, [3])


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ([{"no": no, "value": 0} for no in (1, 2, 3)] + [{"no": 4, "value": 1}], "먼저 묻는 질문의 응답이 빠짐"),
        ([{"no": 0, "value": 2}], "먼저 묻는 질문의 응답이 보기에 없음"),
        ([{"no": 0, "skipped": True}], "먼저 묻는 질문의 응답이 보기에 없음"),
        ([{"no": 0, "value": YES}, {"no": 0, "value": NO}], "두 번 들어옴"),
        ([{"no": 0, "value": YES}], "응답이 빠진 문항: 1번, 2번, 3번, 4번"),
        ([{"no": 0, "value": NO}, {"no": 3, "value": 5}], "3번 문항의 응답이 보기에 없음"),
    ],
)
def test_first_question_answer_is_required_and_checked(answers, message):
    with pytest.raises(InvalidResponses) as error:
        score(sample(), answers)
    assert message in str(error.value)


def test_a_run_that_ends_at_the_first_question_is_kept(client, login_as, db):
    me = login_as("test@school.kr")
    started, student_id = start(client, me)
    run_id = started.json()["id"]

    opened = client.get(f"/api/runs/{run_id}/form", headers=me).json()
    assert opened["gate"] == {"text": "예시 질문: 이어서 물어볼 일이 있습니까?", "continue_values": [1], "value": None}
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).json()["detail"] == "먼저 묻는 질문의 응답이 빠짐"
    assert client.put(f"/api/runs/{run_id}/gate", json={"value": 2}, headers=me).status_code == 422
    assert client.put(f"/api/runs/{run_id}/answers/0", json={"value": 0}, headers=me).status_code == 422

    assert client.put(f"/api/runs/{run_id}/gate", json={"value": NO}, headers=me).status_code == 204
    saved = client.get(f"/api/runs/{run_id}/form", headers=me).json()
    assert (saved["gate"]["value"], saved["answers"]) == (NO, [])
    assert client.delete(f"/api/runs/{run_id}", headers=me).status_code == 409
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204

    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (
        detail["band_label"],
        detail["stopped"],
        detail["crisis_flag"],
        detail["total_score"],
        detail["alerts"],
    ) == (STOPPED, True, False, None, [])
    assert "네 문항은 묻지 않았습니다" in detail["band_guidance"]
    assert (detail["gate"]["text"], detail["gate"]["status"], detail["gate"]["label"], detail["gate"]["history"]) == (
        "예시 질문: 이어서 물어볼 일이 있습니까?",
        "answered",
        "아니요",
        [],
    )
    assert detail["gate"]["answered_at"] is not None
    assert [item["status"] for item in detail["items"]] == ["unanswered"] * 4
    assert db.query(RiskAlert).filter(RiskAlert.run_id == run_id).count() == 0

    row = next(
        row for row in client.get(f"/api/students/{student_id}/runs", headers=me).json()["runs"] if row["id"] == run_id
    )
    assert (row["band_label"], row["finished_at"] is not None, row["seen_count"], row["alert_level"]) == (
        STOPPED,
        True,
        0,
        None,
    )
    today = started.json()["started_at"][:10]
    exported = client.get(f"/api/exports/results?start={today}&end={today}", headers=me).json()["rows"]
    assert [(one["band_label"], one["crisis"]) for one in exported if one["assessment_name"] == "예시 면담 검사"] == [
        (STOPPED, False)
    ]


def test_changing_the_first_answer_keeps_what_was_answered_before(client, login_as):
    me = login_as("test@school.kr")
    run_id = start(client, me, mode="onscreen")[0].json()["id"]

    assert client.put(f"/api/runs/{run_id}/gate", json={"value": YES}, headers=me).status_code == 204
    assert client.put(f"/api/runs/{run_id}/answers/1", json={"value": YES}, headers=me).status_code == 204
    assert client.put(f"/api/runs/{run_id}/answers/3", json={"value": VERY}, headers=me).status_code == 204
    unfinished = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (unfinished["gate"]["label"], unfinished["stopped"], unfinished["finished_at"]) == ("예", False, None)
    listed = client.get(f"/api/runs/{run_id}/form", headers=me).json()
    assert (listed["gate"]["value"], [answer["no"] for answer in listed["answers"]]) == (YES, [1, 3])
    assert client.put(f"/api/runs/{run_id}/gate", json={"value": NO}, headers=me).status_code == 204
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204

    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (detail["band_label"], detail["stopped"], detail["crisis_flag"]) == (STOPPED, True, True)
    assert (detail["gate"]["label"], [old["label"] for old in detail["gate"]["history"]]) == ("아니요", ["예"])
    assert [(item["no"], item["label"]) for item in detail["items"] if item["status"] == "answered"] == [
        (1, "예"),
        (3, "매우 높다"),
    ]
    assert [(alert["item_no"], alert["level"]) for alert in detail["alerts"]] == [(3, "crisis")]


def test_first_question_route_is_only_for_tests_that_have_one(client, login_as):
    me = login_as("test@school.kr")
    rows = client.get("/api/students", headers=me).json()
    student_id = next(row["id"] for row in rows if row["display_code"] == "2-1-07")
    other = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "gad_7", "mode": "onscreen"}, headers=me
    ).json()["id"]

    refused = client.put(f"/api/runs/{other}/gate", json={"value": 0}, headers=me)
    assert (refused.status_code, refused.json()["detail"]) == (422, "먼저 묻는 질문이 없는 검사입니다.")
    assert "gate" not in client.get(f"/api/runs/{other}/form", headers=me).json()
    assert (
        client.get(f"/api/runs/{other}", headers=me).json()["gate"],
        client.put(f"/api/runs/{other}/gate", json={"value": 0}).status_code,
    ) == (None, 401)


def test_runs_scored_before_the_first_answer_was_stored_show_no_first_row(client, login_as, db):
    me = login_as("test@school.kr")
    started, _ = start(client, me)
    run = db.get(AssessmentRun, started.json()["id"])
    run.responses = responses(YES, NO, NOT_AT_ALL, YES)[1:]
    run.band_label, run.finished_at = "낮은 위험", now_kst()
    db.commit()

    detail = client.get(f"/api/runs/{run.id}", headers=me).json()
    assert (detail["gate"], detail["stopped"], detail["band_label"]) == (None, False, "낮은 위험")
