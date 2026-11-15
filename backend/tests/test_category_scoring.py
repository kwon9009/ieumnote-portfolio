"""위험 구분 채점과 P4 Screener 시험 (F23-a).

점수를 더하지 않고 응답의 조합으로 구분 하나를 정하는 채점(scoring.method가 "category"), 문항마다 다른 보기(item.options),
값 목록으로 거는 위기 규칙(values)을 본다. P4 Screener의 위험 구분은 원판 양식(Figure 1)의 표 그대로여야 한다:
Minimal(1번과 2번, 3번과 4번 모두 위험 응답 없음), Lower(1번이나 2번이 위험 응답, 3번과 4번은 없음), Higher(3번이나 4번이 위험 응답).
위험 응답은 1번 '예', 2번 '예', 3번 '어느 정도 있다'와 '매우 높다', 4번 '아니오'다.
"""
import copy
import json

import pytest

from app.models import RiskAlert
from app.services.builtin_assessments import ASSESSMENTS_DIR, sync_builtin_assessments
from app.services.scoring import (DefinitionError, InvalidResponses, check_answer, check_definition, is_crisis_answer, options_of,
                                  score, scoring_method)

NO, YES = 0, 1
NOT_AT_ALL, SOMEWHAT, VERY = 0, 1, 2


def p4() -> dict:
    return json.loads((ASSESSMENTS_DIR / "p4_screener.json").read_text(encoding="utf-8"))


def responses(past, plan, probability, preventive) -> list[dict]:
    """네 문항의 응답. None은 무응답(건너뜀)."""
    return [{"no": no, "skipped": True} if value is None else {"no": no, "value": value}
            for no, value in enumerate([past, plan, probability, preventive], start=1)]


# ── 채점 엔진 ─────────────────────────────────────────────

@pytest.mark.parametrize(("answers", "label", "crisis_items"), [
    ((NO, NO, NOT_AT_ALL, YES), "최소 위험", []),            # 표: 1, 2번 없음 / 3, 4번 없음
    ((YES, NO, NOT_AT_ALL, YES), "낮은 위험", []),           # 과거 시도만
    ((NO, YES, NOT_AT_ALL, YES), "낮은 위험", []),           # 방법을 생각해 봄
    ((YES, YES, NOT_AT_ALL, YES), "낮은 위험", []),
    ((NO, NO, SOMEWHAT, YES), "높은 위험", [3]),             # 가능성이 어느 정도 있다
    ((NO, NO, VERY, YES), "높은 위험", [3]),
    ((NO, NO, NOT_AT_ALL, NO), "높은 위험", [4]),            # 막아 주는 것이 없다: 과거 시도와 계획이 없어도 높은 위험
    ((YES, YES, VERY, NO), "높은 위험", [3, 4]),
])
def test_p4_risk_category_follows_the_original_table(answers, label, crisis_items):
    result = score(p4(), responses(*answers))

    assert (result.band_label, result.crisis_items, result.crisis) == (label, crisis_items, bool(crisis_items))
    assert (result.total, result.prorated, result.item_scores) == (None, False, {})  # 총점과 문항 점수가 없다
    assert result.band_guidance  # 구분마다 안내 글이 있다


@pytest.mark.parametrize(("answers", "label"), [
    ((NO, None, NOT_AT_ALL, YES), None),        # 2번 무응답: 낮은 위험이 아니라고 말할 수 없다
    ((YES, None, NOT_AT_ALL, YES), "낮은 위험"),  # 1번이 이미 위험 응답이라 2번이 없어도 낮은 위험
    ((NO, NO, None, YES), None),                # 3번 무응답: 높은 위험이 아니라고 말할 수 없다
    ((NO, NO, NOT_AT_ALL, None), None),
    ((None, None, SOMEWHAT, None), "높은 위험"),  # 3번이 위험 응답이면 나머지가 없어도 높은 위험
    ((None, None, None, None), None),
])
def test_p4_unanswered_items_never_lower_the_category(answers, label):
    """답하지 않은 문항이 있으면, 더 무거운 구분이 아니라고 말할 수 없을 때 구분하지 않는다. 이미 드러난 무거운 구분은 그대로 낸다."""
    result = score(p4(), responses(*answers))

    assert result.band_label == label
    assert result.skipped_items == [no for no, value in enumerate(answers, start=1) if value is None]


def test_items_can_have_their_own_options():
    definition = p4()

    assert scoring_method(definition) == "category"
    assert [option["label"] for option in options_of(definition, 3)] == ["전혀 없다", "어느 정도 있다", "매우 높다"]
    assert [option["label"] for option in options_of(definition, 1)] == ["아니오", "예"]  # 공통 보기
    check_answer(definition, 3, VERY)
    with pytest.raises(InvalidResponses):
        check_answer(definition, 1, 2)  # 1번은 예와 아니오뿐이다
    with pytest.raises(InvalidResponses):
        score(definition, [{"no": 1, "value": 2}, {"no": 2, "value": 0}, {"no": 3, "value": 0}, {"no": 4, "value": 1}])


def test_crisis_rule_by_value_list():
    """4번은 '아니오'(낮은 값)가 위험 응답이라 값 목록으로 건다. 3번은 기준 값 이상으로 건다."""
    definition = p4()

    assert [is_crisis_answer(definition, 4, value) for value in (NO, YES)] == [True, False]
    assert [is_crisis_answer(definition, 3, value) for value in (NOT_AT_ALL, SOMEWHAT, VERY)] == [False, True, True]
    assert not any(is_crisis_answer(definition, no, YES) for no in (1, 2))  # 낮은 위험의 응답은 위기 알림이 아니다


def broken(change) -> str:
    """정의를 고친 뒤 확인이 내는 문장."""
    definition = copy.deepcopy(p4())
    change(definition)
    with pytest.raises(DefinitionError) as error:
        check_definition(definition)
    return str(error.value)


def test_category_definition_is_checked():
    check_definition(p4())  # 파일 그대로는 통과

    assert "마지막 위험 구분에는 조건" in broken(lambda d: d["scoring"]["categories"][-1].update({"any": [{"item_no": 1, "values": [1]}]}))
    assert "조건(any)이 없음" in broken(lambda d: d["scoring"]["categories"][0].pop("any"))
    assert "문항이 검사에 없음" in broken(lambda d: d["scoring"]["categories"][0]["any"].append({"item_no": 9, "values": [1]}))
    assert "보기에 없음" in broken(lambda d: d["scoring"]["categories"][1]["any"][0].update({"values": [2]}))  # 1번에는 2가 없다
    assert "이름은 비어 있지 않고 서로 달라야" in broken(lambda d: d["scoring"]["categories"][1].update({"label": "높은 위험"}))
    assert "둘 이상이어야" in broken(lambda d: d["scoring"].update({"categories": d["scoring"]["categories"][-1:]}))
    assert "bands를 두지 않음" in broken(lambda d: d["scoring"].update({"bands": [{"min": 0, "max": 1, "label": "x"}]}))
    assert "비례 환산" in broken(lambda d: d["scoring"].update({"missing_rule": {"method": "prorate", "max_missing": 1, "rounding": "half_up", "source": "x"}}))
    assert "종이(면담)로만" in broken(lambda d: d.update({"administration": ["onscreen", "paper"]}))  # 문항마다 보기가 다른 검사
    assert "위기 규칙의 값이 4번 문항의 보기에 없음" in broken(lambda d: d["crisis_rule"][1].update({"values": [5]}))
    assert "함께 둘 수 없음" in broken(lambda d: d["crisis_rule"][1].update({"min_response": 0}))
    assert "덧붙이는 말" in broken(lambda d: d["items"][1]["followup"].update({"values": [7]}))
    assert "3번 문항의 보기는" in broken(lambda d: d["items"][2].update({"options": [{"value": 0, "label": "하나뿐"}]}))


def test_own_options_need_category_scoring():
    """문항마다 보기가 다른 검사는 점수를 더하는 채점으로 등록할 수 없다(점수 범위를 한 가지 보기로 계산한다)."""
    definition = {
        "id": "x", "administration": ["paper"], "scale": [{"value": 0, "label": "아니오"}, {"value": 1, "label": "예"}],
        "items": [{"no": 1, "text": "가", "crisis_flag": False, "options": [{"value": 0, "label": "a"}, {"value": 1, "label": "b"}, {"value": 2, "label": "c"}]}],
        "scoring": {"method": "sum", "min_score": 0, "max_score": 1, "bands": [{"min": 0, "max": 1, "label": "전부"}]}, "crisis_rule": None,
    }
    with pytest.raises(DefinitionError) as error:
        check_definition(definition)
    assert "위험 구분 채점(category)만" in str(error.value)


# ── 실시 주소: 종이(면담)로 시작해 입력하고 채점하기 ──────────────────────

@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def start(client, headers, mode="paper", code="2-1-07"):
    rows = client.get("/api/students", headers=headers).json()
    student_id = next(row["id"] for row in rows if row["display_code"] == code)
    return client.post("/api/runs", json={"student_id": student_id, "assessment_id": "p4_screener", "mode": mode}, headers=headers), student_id


def enter(client, headers, run_id, answers, notes=None):
    for no, value in enumerate(answers, start=1):
        body = {"skipped": True} if value is None else {"value": value, "note": (notes or {}).get(no, "")}
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=headers).status_code == 204
    return client.post(f"/api/runs/{run_id}/submit", headers=headers)


def test_p4_is_interview_only_and_the_form_carries_item_options(client, login_as):
    me = login_as("test@school.kr")

    on_screen, _ = start(client, me, mode="onscreen")
    assert on_screen.status_code == 422 and on_screen.json()["detail"] == "이 검사는 종이(면담)로만 실시합니다."
    listed = {row["id"]: row for row in client.get("/api/assessments", headers=me).json()}["p4_screener"]
    assert (listed["modes"], listed["printable"], listed["has_crisis_item"], listed["item_count"], listed["interview"]) == (["paper"], False, True, 4, True)
    assert "©Copyright 2010 Kurt Kroenke, MD." in listed["source"]  # 허락의 조건: 원 논문 인용과 저작권 줄

    paper, _ = start(client, me)
    form = client.get(f"/api/runs/{paper.json()['id']}/form", headers=me).json()
    by_no = {item["no"]: item for item in form["items"]}
    assert [option["label"] for option in form["options"]] == ["아니오", "예"]
    assert [option["label"] for option in by_no[3]["options"]] == ["전혀 없다", "어느 정도 있다", "매우 높다"]
    assert "options" not in by_no[1] and "followup" not in by_no[1]  # 공통 보기를 쓰는 문항은 번호와 글만
    assert (by_no[2]["followup"], by_no[4]["followup"]) == ({"values": [1], "label": "어떻게요?"}, {"values": [1], "label": "무엇인가요?"})


def test_p4_result_has_a_risk_category_and_no_total(client, login_as, db):
    me = login_as("test@school.kr")
    started, student_id = start(client, me)
    run_id = started.json()["id"]

    submitted = enter(client, me, run_id, (YES, YES, SOMEWHAT, NO), notes={2: "약을 모아 둠", 4: ""})
    assert submitted.status_code == 204

    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (detail["total_score"], detail["max_score"], detail["total_prorated"]) == (None, None, False)
    assert (detail["band_label"], detail["crisis_flag"], detail["assessment"]["scoring"]) == ("높은 위험", True, "category")
    assert "학교의 위기 대응 절차" in detail["band_guidance"] and "청소년 타당화는 없습니다" in detail["cutoff_note"]
    assert "©Copyright 2010 Kurt Kroenke, MD." in detail["assessment"]["source"]
    items = {item["no"]: item for item in detail["items"]}
    assert [items[no]["label"] for no in (1, 2, 3, 4)] == ["예", "예", "어느 정도 있다", "아니오"]
    assert all(item["score"] is None and item["counted"] is False for item in detail["items"])  # 문항 점수가 없다
    assert [items[no]["risk"] for no in (1, 2, 3, 4)] == [True, True, True, True]  # 넷 다 원판 양식의 음영(위험) 응답
    assert items[2]["note"] == "약을 모아 둠" and [items[no]["crisis_item"] for no in (1, 2, 3, 4)] == [False, False, True, True]
    # 위기 알림: 3번과 4번. 점수가 없는 검사라 '(1점)' 같은 말을 붙이지 않는다
    alerts = db.query(RiskAlert).filter(RiskAlert.run_id == run_id).order_by(RiskAlert.item_no).all()
    assert [(alert.item_no, alert.source) for alert in alerts] == [(3, "assessment_item"), (4, "assessment_item")]
    assert alerts[0].detail.startswith("P4 Screener 3번 문항 어느 정도 있다, 종이(실시 ") and "점)" not in alerts[0].detail
    assert alerts[1].detail.startswith("P4 Screener 4번 문항 아니오, 종이(실시 ")
    assert [alert["level"] for alert in detail["alerts"]] == ["crisis", "crisis"]

    history = client.get(f"/api/students/{student_id}/runs", headers=me).json()["runs"]
    row = next(row for row in history if row["id"] == run_id)
    assert (row["total_score"], row["max_score"], row["band_label"], row["assessment"]["scoring"], row["alert_level"]) == (None, None, "높은 위험", "category", "crisis")


def test_p4_lower_risk_has_no_alert_and_unanswered_gives_no_category(client, login_as, db):
    me = login_as("test@school.kr")
    started, _ = start(client, me)
    assert enter(client, me, started.json()["id"], (YES, NO, NOT_AT_ALL, YES)).status_code == 204
    lower = client.get(f"/api/runs/{started.json()['id']}", headers=me).json()
    assert (lower["band_label"], lower["crisis_flag"], lower["alerts"]) == ("낮은 위험", False, [])
    assert [item["risk"] for item in lower["items"]] == [True, False, False, False]  # 1번 '예'만 위험 응답

    again, _ = start(client, me, code="2-3-11")
    assert enter(client, me, again.json()["id"], (NO, NO, None, YES)).status_code == 204  # 3번 무응답
    unknown = client.get(f"/api/runs/{again.json()['id']}", headers=me).json()
    assert (unknown["band_label"], unknown["band_guidance"], unknown["total_score"]) == (None, None, None)
    assert [(alert["item_no"], alert["level"]) for alert in unknown["alerts"]] == [(3, "check")]  # 위기 문항을 건너뛰면 '확인 권장'


def test_results_export_lists_the_category_without_a_total(client, login_as):
    me = login_as("test@school.kr")
    started, _ = start(client, me)
    assert enter(client, me, started.json()["id"], (NO, NO, NOT_AT_ALL, YES)).status_code == 204

    today = started.json()["started_at"][:10]
    rows = client.get(f"/api/exports/results?start={today}&end={today}", headers=me).json()["rows"]
    row = next(row for row in rows if row["assessment_name"] == "P4 Screener")
    assert (row["total_score"], row["band_label"], row["crisis"]) == (None, "최소 위험", False)
