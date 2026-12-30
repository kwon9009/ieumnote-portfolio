import copy
import json
import re

import pytest
from sample_interview import ASSESSMENTS_DIR

from app.services.scoring import (
    DefinitionError,
    InvalidResponses,
    check_answer,
    check_definition,
    check_item,
    counted_items,
    is_crisis_answer,
    is_crisis_item,
    options_of,
    score,
)

ALL_IDS = sorted(path.stem for path in ASSESSMENTS_DIR.glob("*.json"))


def load(assessment_id: str) -> dict:
    return json.loads((ASSESSMENTS_DIR / f"{assessment_id}.json").read_text(encoding="utf-8"))


def answers(*values: int) -> list[dict]:
    """1번부터 차례로 답한 응답 목록."""
    return [{"no": no, "value": value} for no, value in enumerate(values, start=1)]


def answers_with_total(definition: dict, total: int) -> list[dict]:
    """위기 문항은 0점으로 두고 총점이 total이 되는 응답을 만든다."""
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


def test_cats_2_counts_only_the_highest_statement_of_a_group(cats_2):
    values = [0] * 25
    values[8:12] = [3, 1, 0, 2]
    result = score(cats_2, answers(*values))

    assert (result.total, result.band_label) == (3, "정상 범위")
    assert result.item_scores[9] == 3
    assert result.item_scores[12] == 2


def test_counted_items_marks_one_statement_per_group(cats_2, gad_7):
    scores = dict.fromkeys(range(1, 26), 0)
    scores.update({9: 3, 10: 1, 11: 0, 12: 2})
    assert counted_items(cats_2, scores) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25]

    scores.update({9: 3, 10: 3, 11: 3, 12: 3, 13: 1, 14: 2})
    assert [no for no in counted_items(cats_2, scores) if 9 <= no <= 14] == [9, 14]

    without_group_9 = {no: value for no, value in scores.items() if no not in (9, 10, 11, 12)}
    assert (9 in counted_items(cats_2, without_group_9), len(counted_items(cats_2, without_group_9))) == (False, 19)

    assert counted_items(gad_7, dict.fromkeys(range(1, 8), 1)) == [1, 2, 3, 4, 5, 6, 7]


def test_cats_2_max_score_is_twenty_units_times_three(cats_2):
    assert score(cats_2, answers(*[3] * 25)).total == 60
    assert score(cats_2, answers(*[3] * 25)).band_label == "PTSD 가능성"
    assert cats_2["scoring"]["max_score"] == 60
    assert cats_2["scoring"]["cutoff"] == 21
    assert score(cats_2, answers_with_total(cats_2, 21)).band_label == "선별 양성"


def test_cats_2_has_no_missing_rule_and_no_crisis_item(cats_2):
    result = score(cats_2, skipped(answers(*[3] * 25), 12))

    assert (result.total, result.prorated, result.crisis) == (None, False, False)


def test_group_members_need_not_be_answered_together_for_proration(phq_a):
    definition = copy.deepcopy(phq_a)
    for item in definition["items"][:3]:
        item["group"] = "a"
    definition["scoring"]["max_score"] = 21
    definition["scoring"]["bands"][-1]["max"] = 21
    check_definition(definition)
    responses = skipped(answers(3, 1, 2, 1, 1, 1, 1, 1, 0), 2, 3)

    result = score(definition, responses)

    assert (result.total, result.prorated) == (8, True)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d["items"][0].__setitem__("group", ""), "묶음 이름은 빈칸 아닌 글자"),
        (lambda d: d["items"][0].__setitem__("group", "only"), "묶음 'only'에 문항이"),
        (lambda d: [d["items"][i].__setitem__("group", "g") for i in (0, 1)], "채점 단위 8개"),
    ],
)
def test_broken_groups_are_caught(phq_a, change, message):
    definition = copy.deepcopy(phq_a)
    change(definition)
    with pytest.raises(DefinitionError, match=message):
        check_definition(definition)


@pytest.fixture
def gad_7():
    return load("gad_7")


def test_all_zero_is_normal_and_no_crisis(phq_a):
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 0))

    assert (result.total, result.band_label, result.crisis, result.crisis_items) == (0, "정상 수준", False, [])


def test_item_scores_are_kept(phq_a):
    result = score(phq_a, answers(0, 1, 2, 3, 0, 1, 2, 3, 0))

    assert result.item_scores == {1: 0, 2: 1, 3: 2, 4: 3, 5: 0, 6: 1, 7: 2, 8: 3, 9: 0}
    assert result.total == 12
    assert result.band_guidance == "상담 개입 검토 (절단점 10 이상)"


def test_order_and_extra_fields_do_not_matter(phq_a):
    responses = list(reversed(answers(0, 1, 2, 3, 0, 1, 2, 3, 0)))
    responses[0]["note"] = "요즘 잠을 잘 못 자요"

    assert score(phq_a, responses).total == 12


def test_inputs_are_not_changed(phq_a):
    responses = answers(1, 2, 3, 0, 1, 2, 3, 0, 1)
    responses_before, definition_before = copy.deepcopy(responses), copy.deepcopy(phq_a)

    score(phq_a, responses)

    assert responses == responses_before
    assert phq_a == definition_before


@pytest.mark.parametrize(
    ("total", "label"),
    [
        (4, "정상 수준"),
        (5, "경미한 수준"),
        (9, "경미한 수준"),
        (10, "중간 수준"),
        (14, "중간 수준"),
        (15, "다소 심한 수준"),
        (19, "다소 심한 수준"),
        (20, "심한 수준"),
    ],
)
def test_phq_a_band_boundaries(phq_a, total, label):
    result = score(phq_a, answers_with_total(phq_a, total))

    assert (result.total, result.band_label) == (total, label)


@pytest.mark.parametrize(
    ("total", "label"),
    [
        (4, "정상 수준"),
        (5, "경미한 수준"),
        (9, "경미한 수준"),
        (10, "중간 수준"),
        (14, "중간 수준"),
        (15, "심한 수준"),
        (21, "심한 수준"),
    ],
)
def test_gad_7_band_boundaries(gad_7, total, label):
    result = score(gad_7, answers_with_total(gad_7, total))

    assert (result.total, result.band_label) == (total, label)


def test_item_9_alone_is_crisis_even_with_total_1(phq_a):
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 1))

    assert (result.total, result.band_label, result.crisis, result.crisis_items) == (1, "정상 수준", True, [9])


def test_high_total_without_item_9_is_not_crisis(phq_a):
    result = score(phq_a, answers(3, 3, 3, 3, 3, 3, 3, 3, 0))

    assert (result.total, result.band_label, result.crisis) == (24, "심한 수준", False)


def test_phq_a_max_score(phq_a):
    result = score(phq_a, answers(3, 3, 3, 3, 3, 3, 3, 3, 3))

    assert (result.total, result.band_label, result.crisis_items) == (27, "심한 수준", [9])


def test_gad_7_is_never_crisis(gad_7):
    result = score(gad_7, answers(3, 3, 3, 3, 3, 3, 3))

    assert (result.total, result.crisis, result.crisis_items) == (21, False, [])


@pytest.mark.parametrize("assessment_id", ALL_IDS)
def test_every_crisis_rule_fires_at_its_threshold(assessment_id):
    definition = load(assessment_id)
    rules = definition.get("crisis_rule") or []
    rules = rules if isinstance(rules, list) else [rules]

    for rule in rules:
        no = rule["item_no"]
        options = sorted(option["value"] for option in options_of(definition, no))
        lowest = {
            item["no"]: min(option["value"] for option in options_of(definition, item["no"]))
            for item in definition["items"]
        }
        # min_response면 그 값 이상, values면 목록에 있는 값이 위기다
        firing = rule["values"] if "values" in rule else [v for v in options if v >= rule["min_response"]]
        assert firing, f"{assessment_id} {no}번: 위기 값이 하나도 없음"
        # 먼저 묻는 질문(번호 0)에 답해야 문항을 채점한다
        first = [{"no": 0, "value": definition["gate"]["continue_values"][0]}] if definition.get("gate") else []
        for value in options:
            result = score(
                definition,
                first + [{"no": other, "value": value if other == no else low} for other, low in lowest.items()],
            )
            assert (no in result.crisis_items) == (value in firing), f"{assessment_id} {no}번 문항에 {value}"


@pytest.mark.parametrize(
    ("assessment_id", "no", "value", "crisis"),
    [
        ("phq_a", 9, 1, True),
        ("phq_a", 9, 3, True),
        ("phq_a", 9, 0, False),
        ("phq_a", 8, 3, False),
        ("gad_7", 7, 3, False),
    ],
)
def test_is_crisis_answer(assessment_id, no, value, crisis):
    assert is_crisis_answer(load(assessment_id), no, value) is crisis


@pytest.mark.parametrize(
    ("no", "value", "message"),
    [
        (10, 0, "검사에 없는 문항: 10"),
        ("9", 0, "검사에 없는 문항: '9'"),
        (9, 4, "9번 문항의 응답이 보기에 없음: 4"),
        (9, True, "9번 문항의 응답이 보기에 없음: True"),
    ],
)
def test_check_answer_rejects_with_the_same_words_as_score(phq_a, no, value, message):
    with pytest.raises(InvalidResponses, match=re.escape(message)):
        check_answer(phq_a, no, value)


def test_check_answer_accepts_every_option(phq_a):
    for option in phq_a["scale"]:
        check_answer(phq_a, 9, option["value"])


@pytest.mark.parametrize(
    ("assessment_id", "no", "expected"), [("phq_a", 9, True), ("phq_a", 1, False), ("gad_7", 7, False)]
)
def test_is_crisis_item(assessment_id, no, expected):
    assert is_crisis_item(load(assessment_id), no) is expected


def test_check_item(phq_a):
    check_item(phq_a, 9)
    with pytest.raises(InvalidResponses, match=re.escape("검사에 없는 문항: 10")):
        check_item(phq_a, 10)


def skipped(responses, *numbers):
    """고른 문항을 건너뜀으로 바꾼다."""
    return [
        {"no": response["no"], "skipped": True} if response["no"] in numbers else response for response in responses
    ]


def test_a_skipped_item_means_no_total_without_a_rule(gad_7):
    result = score(gad_7, skipped(answers(1, 1, 1, 1, 1, 1, 0), 3))

    assert (result.total, result.band_label, result.band_guidance, result.skipped_items) == (None, None, None, [3])
    assert result.prorated is False
    assert 3 not in result.item_scores
    assert result.item_scores[1] == 1


def test_crisis_is_still_judged_on_answered_items(phq_a):
    result = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 2), 2, 1))

    assert (result.crisis, result.crisis_items, result.skipped_items) == (True, [9], [1, 2])


def test_skipping_the_crisis_item_is_not_a_crisis_answer(phq_a):
    result = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 0), 9))

    assert (result.crisis, result.skipped_items, result.total, result.prorated) == (False, [9], 0, True)


def test_complete_answers_have_no_skips(phq_a):
    result = score(phq_a, answers(0, 0, 0, 0, 0, 0, 0, 0, 0))

    assert (result.total, result.skipped_items, result.prorated) == (0, [], False)


def test_skipped_with_a_value_is_rejected(phq_a):
    responses = answers(0, 0, 0, 0, 0, 0, 0, 0, 1)
    responses[8]["skipped"] = True

    with pytest.raises(InvalidResponses, match=re.escape("9번 문항: 건너뜀과 응답 값이 함께 있음")):
        score(phq_a, responses)


ZEROS = answers(0, 0, 0, 0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize(
    ("responses", "message"),
    [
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
    ],
)
def test_invalid_responses_are_rejected(phq_a, responses, message):
    with pytest.raises(InvalidResponses, match=re.escape(message)):
        score(phq_a, responses)


def test_all_problems_are_reported_together(phq_a):
    with pytest.raises(InvalidResponses) as error:
        score(phq_a, answers(5, 0, 0, 0, 0, 0, 0, 0))

    assert "1번 문항의 응답이 보기에 없음: 5" in str(error.value)
    assert "응답이 빠진 문항: 9번" in str(error.value)


@pytest.mark.parametrize("assessment_id", ALL_IDS)
def test_definition_is_consistent(assessment_id):
    check_definition(load(assessment_id))


def _broken(definition, change):
    broken = copy.deepcopy(definition)
    change(broken)
    return broken


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["scoring"]["bands"][1].update(min=6), "구간이 끊기거나 겹침"),
        (lambda d: d["scoring"]["bands"][-1].update(max=26), "최고점 27까지 닿지 않음"),
        (lambda d: d["items"][8].update(crisis_flag=False), "crisis_flag"),
        (lambda d: d["crisis_rule"].update(item_no=12), "위기 규칙의 문항이 검사에 없음"),
        (lambda d: d["items"].pop(), "점수 범위가 문항과 보기에 안 맞음"),
        (lambda d: d["scoring"]["missing_rule"].update(method="zero"), "모르는 무응답 규칙"),
        (lambda d: d["scoring"]["missing_rule"].update(max_missing=9), "max_missing"),
        (lambda d: d["scoring"]["missing_rule"].update(rounding="bankers"), "지원하지 않는 반올림"),
        (lambda d: d["scoring"]["missing_rule"].pop("source"), "출처(source)"),
        (lambda d: d["scoring"].update(cutoff=99), "절단점이 점수 범위 밖"),
    ],
)
def test_broken_definitions_are_caught(phq_a, change, message):
    with pytest.raises(DefinitionError, match=re.escape(message)):
        check_definition(_broken(phq_a, change))


@pytest.mark.parametrize(
    ("values", "skips", "total", "label"),
    [
        ([1, 1, 1, 1, 1, 1, 1, 1, 0], (9,), 9, "경미한 수준"),
        ([1, 1, 1, 1, 1, 1, 1, 0, 0], (8, 9), 9, "경미한 수준"),
        ([1, 1, 1, 1, 0, 0, 0, 0, 0], (9,), 5, "경미한 수준"),
        ([3, 3, 3, 3, 0, 0, 0, 0, 0], (9,), 14, "중간 수준"),
        ([1, 1, 1, 0, 0, 0, 0, 0, 0], (9,), 3, "정상 수준"),
        ([1, 1, 1, 1, 1, 0, 0, 0, 0], (8, 9), 6, "경미한 수준"),
    ],
)
def test_phq_a_prorates_one_or_two_skipped_items(phq_a, values, skips, total, label):
    result = score(phq_a, skipped(answers(*values), *skips))

    assert (result.total, result.band_label, result.prorated) == (total, label, True)


def test_phq_a_three_skipped_items_mean_no_total(phq_a):
    result = score(phq_a, skipped(answers(1, 1, 1, 1, 1, 1, 1, 1, 1), 1, 2, 3))

    assert (result.total, result.band_label, result.prorated, result.skipped_items) == (None, None, False, [1, 2, 3])


def test_a_definition_without_a_missing_rule_never_prorates(phq_a):
    without_rule = copy.deepcopy(phq_a)
    del without_rule["scoring"]["missing_rule"]

    result = score(without_rule, skipped(answers(1, 1, 1, 1, 1, 1, 1, 1, 0), 9))

    assert (result.total, result.prorated) == (None, False)


def test_proration_does_not_touch_the_crisis_judgment(phq_a):
    crisis = score(phq_a, skipped(answers(0, 0, 0, 0, 0, 0, 0, 0, 1), 1))
    skipped_nine = score(phq_a, skipped(answers(3, 3, 3, 3, 3, 3, 3, 3, 0), 9))

    assert (crisis.crisis, crisis.crisis_items, crisis.prorated) == (True, [9], True)
    assert (skipped_nine.crisis, skipped_nine.total, skipped_nine.prorated) == (False, 27, True)
