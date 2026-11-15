"""채점 엔진 시험 (app/services/scoring.py). 순수 함수라 DB도 서버도 필요 없다."""
import copy
import json
import re
from pathlib import Path

import pytest

from app.services.scoring import (DefinitionError, InvalidResponses, check_answer, check_definition, check_item,
                                  counted_items, is_crisis_answer, is_crisis_item, options_of, score)

ASSESSMENTS_DIR = Path(__file__).resolve().parents[2] / "data" / "assessments"  # 저장소의 data/assessments
ALL_IDS = sorted(path.stem for path in ASSESSMENTS_DIR.glob("*.json"))  # 검사 정의 파일이 늘면 아래 시험이 자동으로 늘어난다


def load(assessment_id: str) -> dict:
    return json.loads((ASSESSMENTS_DIR / f"{assessment_id}.json").read_text(encoding="utf-8"))


def answers(*values: int) -> list[dict]:
    """1번 문항부터 차례로 응답 목록을 만든다. answers(0, 1, 2) → [{"no": 1, "value": 0}, {"no": 2, "value": 1}, ...]"""
    return [{"no": no, "value": value} for no, value in enumerate(values, start=1)]


def answers_with_total(definition: dict, total: int) -> list[dict]:
    """위기 문항은 0으로 두고, 나머지 문항을 앞에서부터 채워 원하는 총점을 만든다 (구간 경계 시험용)."""
    top = max(option["value"] for option in definition["scale"])
    left = total
    responses = []
    for item in definition["items"]:
        value = 0 if item.get("crisis_flag") else min(top, left)
        left -= value
        responses.append({"no": item["no"], "value": value})
    assert left == 0, "위기 문항을 빼고는 이 총점을 만들 수 없음"
    return responses


@pytest.fixture
def phq_a():
    return load("phq_a")


@pytest.fixture
def cats_2():
    return load("cats_2")


# ── 묶음(group) 규칙 (F19-a, 결정 95): CATS-2 9번(진술 넷) · 10번 · 15번은 가장 높은 점수 하나만 센다 ──

def test_cats_2_counts_only_the_highest_statement_of_a_group(cats_2):
    """9번 묶음(우리 번호 9~12)에 3 · 1 · 0 · 2라고 답하면 묶음 점수는 3 하나 — 네 진술을 다 더한 6이 아니다. 나머지는 0이라 총점 3."""
    values = [0] * 25
    values[8:12] = [3, 1, 0, 2]
    result = score(cats_2, answers(*values))

    assert (result.total, result.band_label) == (3, "정상 범위")
    assert result.item_scores[9] == 3 and result.item_scores[12] == 2  # 문항별 점수는 그대로 남는다(결과 화면)


def test_counted_items_marks_one_statement_per_group(cats_2, gad_7):
    """총점에 들어간 문항(F19-b, 결과 화면의 괄호 표시): 묶음은 가장 높은 점수의 첫 진술 하나. 9~12번에 3 · 1 · 0 · 2면 9번만, 넷 다 3이어도 9번만.
    묶음 없는 문항은 답했으면 전부 들어간다. 묶음 진술을 하나도 답하지 않으면 그 묶음은 빠진다. 묶음 없는 검사(GAD-7)는 답한 문항 전부."""
    scores = {no: 0 for no in range(1, 26)}
    scores.update({9: 3, 10: 1, 11: 0, 12: 2})
    assert counted_items(cats_2, scores) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25]

    scores.update({9: 3, 10: 3, 11: 3, 12: 3, 13: 1, 14: 2})
    assert [no for no in counted_items(cats_2, scores) if 9 <= no <= 14] == [9, 14]

    without_group_9 = {no: value for no, value in scores.items() if no not in (9, 10, 11, 12)}
    assert (9 in counted_items(cats_2, without_group_9), len(counted_items(cats_2, without_group_9))) == (False, 19)

    assert counted_items(gad_7, {no: 1 for no in range(1, 8)}) == [1, 2, 3, 4, 5, 6, 7]


def test_cats_2_max_score_is_twenty_units_times_three(cats_2):
    """25줄이지만 채점 단위는 20개(묶음 셋이 각각 하나) — 전부 3이면 60, 구간은 'PTSD 가능성'. 절단점 21은 '선별 양성'의 시작."""
    assert score(cats_2, answers(*[3] * 25)).total == 60
    assert score(cats_2, answers(*[3] * 25)).band_label == "PTSD 가능성"
    assert cats_2["scoring"]["max_score"] == 60 and cats_2["scoring"]["cutoff"] == 21
    assert score(cats_2, answers_with_total(cats_2, 21)).band_label == "선별 양성"


def test_cats_2_has_no_missing_rule_and_no_crisis_item(cats_2):
    """원판에 무응답 규칙과 위기 문항이 없다 — 한 진술이라도 건너뛰면 총점 없음, 위기 알림은 나지 않는다."""
    result = score(cats_2, skipped(answers(*[3] * 25), 12))

    assert (result.total, result.prorated, result.crisis) == (None, False, False)


def test_group_members_need_not_be_answered_together_for_proration(phq_a):
    """묶음이 있는 검사가 비례 환산을 쓰면 단위로 센다: 9문항을 1~3(묶음 'a') + 4~9로 두면 단위 7개. 묶음의 두 진술을 건너뛰어도 한 진술이 답했으면 그 단위는 답한 것이라
    총점은 환산 없이 그대로(8 × 7 ÷ 7). 다만 건너뛴 진술이 있으니 '환산' 표시는 남는다 — 건너뛴 진술이 더 높았을 수 있다는 것을 결과 화면이 알리게."""
    definition = copy.deepcopy(phq_a)
    for item in definition["items"][:3]:
        item["group"] = "a"
    definition["scoring"]["max_score"] = 21
    definition["scoring"]["bands"][-1]["max"] = 21
    check_definition(definition)
    responses = skipped(answers(3, 1, 2, 1, 1, 1, 1, 1, 0), 2, 3)  # 묶음 'a'는 1번만 답함(3점), 나머지 단위 여섯은 1 · 1 · 1 · 1 · 1 · 0

    result = score(definition, responses)

    assert (result.total, result.prorated) == (8, True)  # 단위 일곱이 모두 답했으니 값은 3 + 5 = 8 그대로, 건너뛴 진술이 있어 '환산' 표시


@pytest.mark.parametrize("change, message", [
    (lambda d: d["items"][0].__setitem__("group", ""), "묶음 이름은 빈칸 아닌 글자"),
    (lambda d: d["items"][0].__setitem__("group", "only"), "묶음 'only'에 문항이"),
    (lambda d: [d["items"][i].__setitem__("group", "g") for i in (0, 1)], "채점 단위 8개"),
])
def test_broken_groups_are_caught(phq_a, change, message):
    definition = copy.deepcopy(phq_a)
    change(definition)
    with pytest.raises(DefinitionError, match=message):
        check_definition(definition)


@pytest.fixture
def gad_7():
    return load("gad_7")


# ── 기본 동작 ──────────────────────────────────────────────

def test_all_zero_is_normal_and_no_crisis(phq_a):
    """전부 0점 → 정상 수준, 위기 아님."""
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 0))

    assert (result.total, result.band_label, result.crisis, result.crisis_items) == (0, "정상 수준", False, [])


def test_item_scores_are_kept(phq_a):
    """문항별 점수가 남는다 (결과 화면의 문항별 점수)."""
    result = score(phq_a, answers(0, 1, 2, 3, 0, 1, 2, 3, 0))

    assert result.item_scores == {1: 0, 2: 1, 3: 2, 4: 3, 5: 0, 6: 1, 7: 2, 8: 3, 9: 0}
    assert result.total == 12
    assert result.band_guidance == "상담 개입 검토 (절단점 10 이상)"


def test_order_and_extra_fields_do_not_matter(phq_a):
    """응답 순서가 섞여도, 문항별 한 줄 입력(note)이 붙어도 점수는 같다."""
    responses = list(reversed(answers(0, 1, 2, 3, 0, 1, 2, 3, 0)))
    responses[0]["note"] = "요즘 잠을 잘 못 자요"

    assert score(phq_a, responses).total == 12


def test_inputs_are_not_changed(phq_a):
    """순수 함수: 받은 정의와 응답을 고치지 않는다."""
    responses = answers(1, 2, 3, 0, 1, 2, 3, 0, 1)
    responses_before, definition_before = copy.deepcopy(responses), copy.deepcopy(phq_a)

    score(phq_a, responses)

    assert responses == responses_before
    assert phq_a == definition_before


# ── 구간 경계: 경계에서 틀리는 버그가 가장 흔하다 ──────────────────

@pytest.mark.parametrize(("total", "label"), [
    (4, "정상 수준"), (5, "경미한 수준"),
    (9, "경미한 수준"), (10, "중간 수준"),
    (14, "중간 수준"), (15, "다소 심한 수준"),
    (19, "다소 심한 수준"), (20, "심한 수준"),
])
def test_phq_a_band_boundaries(phq_a, total, label):
    result = score(phq_a, answers_with_total(phq_a, total))

    assert (result.total, result.band_label) == (total, label)


@pytest.mark.parametrize(("total", "label"), [
    (4, "정상 수준"), (5, "경미한 수준"),
    (9, "경미한 수준"), (10, "중간 수준"),
    (14, "중간 수준"), (15, "심한 수준"),
    (21, "심한 수준"),
])
def test_gad_7_band_boundaries(gad_7, total, label):
    result = score(gad_7, answers_with_total(gad_7, total))

    assert (result.total, result.band_label) == (total, label)


# ── 위기 규칙: 총점과 상관없다 ────────────────────────────────

def test_item_9_alone_is_crisis_even_with_total_1(phq_a):
    """9번만 1점, 나머지 0점 → 총점 1(정상 수준)이어도 위기."""
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 1))

    assert (result.total, result.band_label, result.crisis, result.crisis_items) == (1, "정상 수준", True, [9])


def test_high_total_without_item_9_is_not_crisis(phq_a):
    """총점이 높아도 9번이 0이면 위기 규칙은 걸리지 않는다 (높은 점수는 구간으로 드러난다)."""
    result = score(phq_a, answers(3, 3, 3, 3, 3, 3, 3, 3, 0))

    assert (result.total, result.band_label, result.crisis) == (24, "심한 수준", False)


def test_phq_a_max_score(phq_a):
    result = score(phq_a, answers(3, 3, 3, 3, 3, 3, 3, 3, 3))

    assert (result.total, result.band_label, result.crisis_items) == (27, "심한 수준", [9])


def test_gad_7_is_never_crisis(gad_7):
    """GAD-7은 위기 규칙이 없다 → 어떤 응답이든 위기 아님."""
    result = score(gad_7, answers(3, 3, 3, 3, 3, 3, 3))

    assert (result.total, result.crisis, result.crisis_items) == (21, False, [])


@pytest.mark.parametrize("assessment_id", ALL_IDS)
def test_every_crisis_rule_fires_at_its_threshold(assessment_id):
    """검사마다 위기 시험: 위기 문항에 기준 값을 넣으면 반드시 위기, 기준보다 낮으면 위기가 아니다.
    위기 규칙이 빠지거나 바뀌면 이 시험이 실패한다 (외부 의견 '위기 감지 누락'에 대한 답의 첫 겹)."""
    definition = load(assessment_id)
    rules = definition.get("crisis_rule") or []
    rules = rules if isinstance(rules, list) else [rules]

    for rule in rules:
        no = rule["item_no"]
        options = sorted(option["value"] for option in options_of(definition, no))  # 그 문항의 보기 (문항마다 보기가 다른 검사, F23-a)
        lowest = {item["no"]: min(option["value"] for option in options_of(definition, item["no"])) for item in definition["items"]}  # 나머지는 모두 가장 낮은 값
        # 위기 값: 기준 값 이상(min_response)이거나 값 목록(values, F23-a). 나머지 보기는 위기가 아니다
        firing = rule["values"] if "values" in rule else [v for v in options if v >= rule["min_response"]]
        assert firing, f"{assessment_id} {no}번: 위기 값이 하나도 없음"
        # 먼저 묻는 질문이 있는 검사 (F23-e, P4 Screener): 이어서 묻는 답(번호 0)이 있어야 문항을 채점한다
        first = [{"no": 0, "value": definition["gate"]["continue_values"][0]}] if definition.get("gate") else []
        for value in options:
            result = score(definition, first + [{"no": other, "value": value if other == no else low} for other, low in lowest.items()])
            assert (no in result.crisis_items) == (value in firing), f"{assessment_id} {no}번 문항에 {value}"


# ── 응답 하나씩 (2-4 ②: 문항마다 저장할 때) ─────────────────────

@pytest.mark.parametrize(("assessment_id", "no", "value", "crisis"), [
    ("phq_a", 9, 1, True), ("phq_a", 9, 3, True), ("phq_a", 9, 0, False),
    ("phq_a", 8, 3, False),  # 위기 문항이 아니면 최고점이어도 아니다
    ("gad_7", 7, 3, False),  # 위기 규칙이 없는 검사
])
def test_is_crisis_answer(assessment_id, no, value, crisis):
    """응답 하나의 위기 판단 — score()의 위기 판단과 같은 함수다."""
    assert is_crisis_answer(load(assessment_id), no, value) is crisis


@pytest.mark.parametrize(("no", "value", "message"), [
    (10, 0, "검사에 없는 문항: 10"),
    ("9", 0, "검사에 없는 문항: '9'"),
    (9, 4, "9번 문항의 응답이 보기에 없음: 4"),
    (9, True, "9번 문항의 응답이 보기에 없음: True"),
])
def test_check_answer_rejects_with_the_same_words_as_score(phq_a, no, value, message):
    """응답 하나 확인 — 거부 문구가 score()와 같다 (화면에 보이는 이유가 한 가지로)."""
    with pytest.raises(InvalidResponses, match=re.escape(message)):
        check_answer(phq_a, no, value)


def test_check_answer_accepts_every_option(phq_a):
    for option in phq_a["scale"]:
        check_answer(phq_a, 9, option["value"])  # 예외가 나지 않으면 통과


@pytest.mark.parametrize(("assessment_id", "no", "expected"), [("phq_a", 9, True), ("phq_a", 1, False), ("gad_7", 7, False)])
def test_is_crisis_item(assessment_id, no, expected):
    """위기 규칙이 걸린 문항인가 — 건너뛰면 '확인 권장'을 보낼 문항."""
    assert is_crisis_item(load(assessment_id), no) is expected


def test_check_item(phq_a):
    check_item(phq_a, 9)  # 있는 문항이면 통과
    with pytest.raises(InvalidResponses, match=re.escape("검사에 없는 문항: 10")):
        check_item(phq_a, 10)


# ── 건너뛴 문항 (2-4 ②-b) ────────────────────────────────

def skipped(responses, *numbers):
    """응답 목록에서 그 문항들을 '건너뜀'으로 바꾼다."""
    return [{"no": response["no"], "skipped": True} if response["no"] in numbers else response for response in responses]


def test_a_skipped_item_means_no_total_without_a_rule(gad_7):
    """무응답 규칙이 '환산 안 함'인 검사(GAD-7)는 한 문항만 건너뛰어도 총점 · 구간을 내지 않는다 (2026-10-21 결정)."""
    result = score(gad_7, skipped(answers(1, 1, 1, 1, 1, 1, 0), 3))

    assert (result.total, result.band_label, result.band_guidance, result.skipped_items) == (None, None, None, [3])
    assert result.prorated is False
    assert 3 not in result.item_scores and result.item_scores[1] == 1


def test_crisis_is_still_judged_on_answered_items(phq_a):
    """다른 문항을 건너뛰어도, 답한 위기 문항은 위기로 본다."""
    result = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 2), 2, 1))

    assert (result.crisis, result.crisis_items, result.skipped_items) == (True, [9], [1, 2])


def test_skipping_the_crisis_item_is_not_a_crisis_answer(phq_a):
    """9번을 건너뛴 것은 위기 '응답'이 아니다 — 대신 저장 단계에서 '확인 권장' 알림을 보낸다 (실시 주소 시험)."""
    result = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 0), 9))

    assert (result.crisis, result.skipped_items, result.total, result.prorated) == (False, [9], 0, True)


def test_complete_answers_have_no_skips(phq_a):
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 0))

    assert (result.total, result.skipped_items, result.prorated) == (0, [], False)


def test_skipped_with_a_value_is_rejected(phq_a):
    """건너뜀과 값이 함께 있으면 어느 쪽인지 알 수 없어 거부한다."""
    responses = answers(0, 0, 0, 0, 0, 0, 0, 0, 1)
    responses[8]["skipped"] = True

    with pytest.raises(InvalidResponses, match=re.escape("9번 문항: 건너뜀과 응답 값이 함께 있음")):
        score(phq_a, responses)


# ── 잘못된 응답은 채점을 거부 ────────────────────────────────

ZEROS = answers(0, 0, 0, 0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize(("responses", "message"), [
    (answers(0, 0, 0, 0, 0, 0, 0, 0), "응답이 빠진 문항: 9번"),
    ([], "응답이 빠진 문항: 1번, 2번"),
    (answers(0, 0, 0, 0, 0, 0, 0, 0, 4), "9번 문항의 응답이 보기에 없음: 4"),
    (answers(0, 0, 0, 0, 0, 0, 0, 0, -1), "9번 문항의 응답이 보기에 없음: -1"),
    (answers(0, 0, 0, 0, 0, 0, 0, 0, "2"), "9번 문항의 응답이 보기에 없음: '2'"),
    (answers(0, 0, 0, 0, 0, 0, 0, 0, 1.5), "9번 문항의 응답이 보기에 없음: 1.5"),
    (answers(0, 0, 0, 0, 0, 0, 0, 0, True), "9번 문항의 응답이 보기에 없음: True"),
    (ZEROS + [{"no": 3, "value": 1}], "같은 문항이 두 번 들어옴: 3번"),
    (ZEROS + [{"no": 10, "value": 0}], "검사에 없는 문항: 10"),
    (ZEROS[:8] + [{"no": "9", "value": 0}], "검사에 없는 문항: '9'"),
    ({"1": 0}, "응답은 문항별 목록이어야 합니다."),
])
def test_invalid_responses_are_rejected(phq_a, responses, message):
    """문항 누락 · 보기 밖 값 · 중복 · 없는 문항 → 채점하지 않고 거부한다. 틀린 점수가 조용히 저장되는 것을 막는다."""
    with pytest.raises(InvalidResponses, match=re.escape(message)):
        score(phq_a, responses)


def test_all_problems_are_reported_together(phq_a):
    """문제가 여러 개면 한 번에 다 알려 준다 (하나 고치고 다시 보내기를 반복하지 않게)."""
    with pytest.raises(InvalidResponses) as error:
        score(phq_a, answers(5, 0, 0, 0, 0, 0, 0, 0))

    assert "1번 문항의 응답이 보기에 없음: 5" in str(error.value)
    assert "응답이 빠진 문항: 9번" in str(error.value)


# ── 검사 정의 점검: data/assessments의 모든 검사 ────────────────────

@pytest.mark.parametrize("assessment_id", ALL_IDS)
def test_definition_is_consistent(assessment_id):
    """문항 번호 · 보기 · 점수 범위 · 구간(빈틈 · 겹침 없음) · 위기 표시가 서로 맞는다."""
    check_definition(load(assessment_id))


def _broken(definition, change):
    broken = copy.deepcopy(definition)
    change(broken)
    return broken


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["scoring"]["bands"][1].update(min=6), "구간이 끊기거나 겹침"),  # 5점이 어느 구간에도 없음
    (lambda d: d["scoring"]["bands"][-1].update(max=26), "최고점 27까지 닿지 않음"),
    (lambda d: d["items"][8].update(crisis_flag=False), "crisis_flag"),  # 9번 위기 표시가 빠짐
    (lambda d: d["crisis_rule"].update(item_no=12), "위기 규칙의 문항이 검사에 없음"),
    (lambda d: d["items"].pop(), "점수 범위가 문항과 보기에 안 맞음"),
    (lambda d: d["scoring"]["missing_rule"].update(method="zero"), "모르는 무응답 규칙"),  # 0점 채우기 같은 규칙은 없다
    (lambda d: d["scoring"]["missing_rule"].update(max_missing=9), "max_missing"),  # 다 건너뛰어도 환산하게 됨
    (lambda d: d["scoring"]["missing_rule"].update(rounding="bankers"), "지원하지 않는 반올림"),
    (lambda d: d["scoring"]["missing_rule"].pop("source"), "출처(source)"),
    (lambda d: d["scoring"].update(cutoff=99), "절단점이 점수 범위 밖"),  # 추이 그래프 기준선이 축 밖으로 나가게 됨 (4-3)
])
def test_broken_definitions_are_caught(phq_a, change, message):
    """정의 파일을 잘못 고치면 check_definition이 잡아낸다."""
    with pytest.raises(DefinitionError, match=re.escape(message)):
        check_definition(_broken(phq_a, change))


# ── 무응답 환산 (2-4 ②-c) ────────────────────────────────

@pytest.mark.parametrize(("values", "skips", "total", "label"), [
    ([1, 1, 1, 1, 1, 1, 1, 1, 0], (9,), 9, "경미한 수준"),     # 8문항 합 8 → 8 × 9 ÷ 8 = 9
    ([1, 1, 1, 1, 1, 1, 1, 0, 0], (8, 9), 9, "경미한 수준"),  # 7문항 합 7 → 9
    ([1, 1, 1, 1, 0, 0, 0, 0, 0], (9,), 5, "경미한 수준"),     # 합 4 → 4.5 → 0.5는 올림 → 5 (파이썬 round면 4 = 정상 수준)
    ([3, 3, 3, 3, 0, 0, 0, 0, 0], (9,), 14, "중간 수준"),      # 합 12 → 13.5 → 14
    ([1, 1, 1, 0, 0, 0, 0, 0, 0], (9,), 3, "정상 수준"),       # 합 3 → 3.375 → 3
    ([1, 1, 1, 1, 1, 0, 0, 0, 0], (8, 9), 6, "경미한 수준"),   # 7문항 합 5 → 6.43 → 6
])
def test_phq_a_prorates_one_or_two_skipped_items(phq_a, values, skips, total, label):
    """PHQ-A: 1~2문항을 건너뛰면 (답한 합 × 9) ÷ 답한 수를 가장 가까운 정수로 — APA판 규칙. 환산했다는 표시도 남긴다."""
    result = score(phq_a, skipped(answers(*values), *skips))

    assert (result.total, result.band_label, result.prorated) == (total, label, True)


def test_phq_a_three_skipped_items_mean_no_total(phq_a):
    """3문항 이상 건너뛰면 총점을 쓰지 않는다 — APA판 규칙."""
    result = score(phq_a, skipped(answers(1, 1, 1, 1, 1, 1, 1, 1, 1), 1, 2, 3))

    assert (result.total, result.band_label, result.prorated, result.skipped_items) == (None, None, False, [1, 2, 3])


def test_a_definition_without_a_missing_rule_never_prorates(phq_a):
    """정의 파일에 무응답 규칙이 없으면 '환산 안 함'으로 본다 — 규칙을 모르는 검사에서 점수를 지어내지 않게."""
    without_rule = copy.deepcopy(phq_a)
    del without_rule["scoring"]["missing_rule"]

    result = score(without_rule, skipped(answers(1, 1, 1, 1, 1, 1, 1, 1, 0), 9))

    assert (result.total, result.prorated) == (None, False)


def test_proration_does_not_touch_the_crisis_judgment(phq_a):
    """환산은 총점에만 — 다른 문항을 건너뛰어도 9번 위기 응답은 그대로 위기, 9번을 건너뛰면 위기 '응답'은 아니다."""
    crisis = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 1), 1))
    skipped_nine = score(phq_a, skipped(answers(3, 3, 3, 3, 3, 3, 3, 3, 0), 9))

    assert (crisis.crisis, crisis.crisis_items, crisis.prorated) == (True, [9], True)
    assert (skipped_nine.crisis, skipped_nine.total, skipped_nine.prorated) == (False, 27, True)
