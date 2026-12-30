"""검사 채점. 검사 정의(data/assessments/*.json)와 응답으로 총점과 구간, 위기 여부를 계산한다.

DB나 현재 시각을 쓰지 않는 순수 함수라, 종이 입력과 화면 실시, 학급 실시가 모두 같은 코드로 채점된다.

채점 방식(scoring.method)은 두 가지다.
- sum: 문항 점수를 더해 구간을 정한다. group이 같은 문항은 가장 높은 점수 하나만 센다(CATS-2 9번 등).
- category: 점수를 더하지 않고 응답의 조합으로 위험 구분을 정한다(P4).

gate가 있는 검사는 문항보다 먼저 묻는 질문이 있다. 답에 따라 문항을 묻지 않고 마치기도 한다.
"""

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any


class InvalidResponses(ValueError):
    """응답이 검사 정의와 맞지 않아 채점할 수 없다."""


class DefinitionError(ValueError):
    """검사 정의(JSON)가 잘못됐다."""


GATE_NO = 0  # 먼저 묻는 질문의 응답 번호. 문항 번호는 1부터라 겹치지 않는다


@dataclass(frozen=True)
class ScoreResult:
    total: int | None  # 건너뛴 문항 때문에 계산할 수 없으면 None
    band_label: str | None
    band_guidance: str | None
    crisis: bool
    crisis_items: list[int]
    item_scores: dict[int, int]  # {문항 번호: 점수}
    skipped_items: list[int]
    prorated: bool  # 건너뛴 문항이 있어 비례 환산한 총점


def score(definition: dict[str, Any], responses: list[dict[str, Any]]) -> ScoreResult:
    """응답을 채점한다.

    응답은 [{"no": 1, "value": 2}, {"no": 9, "skipped": true}] 형식이다. 답하지도 건너뛰지도 않은 문항이 있으면 거부한다.
    """
    gate = definition.get("gate")
    if gate is not None:
        answer, responses = _split_gate(definition, responses)
        if answer not in gate["continue_values"]:
            # 문항을 묻지 않고 마친 실시. 구분 대신 그 응답을 적은 말을 결과로 남긴다
            values, skipped = _checked_values(definition, responses, partial=True)
            crisis_items = _crisis_items(definition, values)
            stop = gate["stop"]
            return ScoreResult(
                total=None,
                band_label=stop["label"],
                band_guidance=stop.get("guidance", ""),
                crisis=bool(crisis_items),
                crisis_items=crisis_items,
                item_scores={},
                skipped_items=skipped,
                prorated=False,
            )
    values, skipped = _checked_values(definition, responses)
    crisis_items = _crisis_items(definition, values)
    if scoring_method(definition) == "category":
        category = _category(definition, values)
        return ScoreResult(
            total=None,
            band_label=category["label"] if category else None,
            band_guidance=category.get("guidance", "") if category else None,
            crisis=bool(crisis_items),
            crisis_items=crisis_items,
            item_scores={},
            skipped_items=skipped,
            prorated=False,
        )
    item_scores = {no: item_score(definition, no, values[no]) for no in sorted(values)}
    total, prorated = _total_with_missing(definition, item_scores, skipped)
    band = _band(definition, total) if total is not None else None
    return ScoreResult(
        total=total,
        band_label=band["label"] if band else None,
        band_guidance=band.get("guidance", "") if band else None,
        crisis=bool(crisis_items),
        crisis_items=crisis_items,
        item_scores=item_scores,
        skipped_items=skipped,
        prorated=prorated,
    )


def check_definition(definition: dict[str, Any]) -> None:
    """검사 정의를 확인한다. 문제를 모두 모아 DefinitionError로 알린다."""
    problems: list[str] = []
    numbers = [item.get("no") for item in definition.get("items", [])]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append(f"문항 번호는 1부터 빠짐없이 이어져야 함: {numbers}")
    options = [option.get("value") for option in definition.get("scale", [])]
    if not options or not all(_is_int(v) for v in options) or len(set(options)) != len(options):
        problems.append(f"보기 값은 겹치지 않는 정수여야 함: {options}")
    # 묶음은 문항이 둘 이상이어야 한다. 하나뿐이면 이름을 잘못 적었을 가능성이 크다
    groups: dict[str, list] = {}
    for item in definition.get("items", []):
        group = item.get("group")
        if group is None:
            continue
        if not isinstance(group, str) or not group.strip():
            problems.append(f"{item.get('no')}번 문항의 묶음 이름은 빈칸 아닌 글자여야 함: {group!r}")
        else:
            groups.setdefault(group, []).append(item.get("no"))
    for name, members in groups.items():
        if len(members) < 2:
            problems.append(
                f"묶음 '{name}'에 문항이 {members} 하나뿐. 묶음은 둘 이상이어야 한다(가장 높은 점수 하나만 센다)"
            )
    unit_count = len(_units(definition))

    scoring = definition.get("scoring", {})
    method = scoring.get("method")
    # 문항마다 따로 정한 보기
    own_options = [item for item in definition.get("items", []) if item.get("options") is not None]
    for item in own_options:
        own = item["options"] if isinstance(item["options"], list) else []
        own_values = [option.get("value") if isinstance(option, dict) else None for option in own]
        named = all(
            isinstance(option, dict) and isinstance(option.get("label"), str) and option["label"].strip()
            for option in own
        )
        if (
            len(own) < 2
            or not all(_is_int(v) for v in own_values)
            or len(set(own_values)) != len(own_values)
            or not named
        ):
            problems.append(
                f"{item.get('no')}번 문항의 보기는 겹치지 않는 정수 값과 이름이 둘 이상이어야 함: {own_values}"
            )
    # 특정 보기를 골랐을 때 덧붙여 적는 칸
    for item in definition.get("items", []):
        followup = item.get("followup")
        if followup is None:
            continue
        listed = followup.get("values") if isinstance(followup, dict) else None
        label = followup.get("label") if isinstance(followup, dict) else None
        if (
            not isinstance(listed, list)
            or not listed
            or not set(listed) <= _option_values(definition, item.get("no"))
            or not isinstance(label, str)
            or not label.strip()
        ):
            problems.append(
                f"{item.get('no')}번 문항의 덧붙이는 말(followup)은 그 문항의 보기 값 목록과 물음이 있어야 함: {followup!r}"
            )
    # 상담사 옆에서만 실시하는 검사
    if "supervised" in definition and not isinstance(definition["supervised"], bool):
        problems.append(f"상담사 옆에서만 실시하는지(supervised)는 참 또는 거짓이어야 함: {definition['supervised']!r}")
    if "instruction_self" in definition and not isinstance(definition["instruction_self"], str):
        problems.append(
            "학생에게 보이는 안내문(instruction_self)은 글이어야 함. 빈 글이면 학생 화면에 안내문을 두지 않는다"
        )
    # 문항보다 먼저 묻는 질문
    gate = definition.get("gate")
    if gate is not None:
        text = gate.get("text") if isinstance(gate, dict) else None
        passing = gate.get("continue_values") if isinstance(gate, dict) else None
        if (
            not isinstance(text, str)
            or not text.strip()
            or not isinstance(passing, list)
            or not passing
            or not all(_is_int(value) for value in passing)
            or not set(passing) < set(options)
        ):
            problems.append(
                f"먼저 묻는 질문(gate)에는 글과, 이어서 문항을 묻는 보기 값(continue_values)이 있어야 함. 값은 공통 보기의 일부여야 함: {gate!r}"
            )
        stop = gate.get("stop") if isinstance(gate, dict) else None
        label = stop.get("label") if isinstance(stop, dict) else None
        guidance = stop.get("guidance", "") if isinstance(stop, dict) else None
        categories = scoring.get("categories") if isinstance(scoring.get("categories"), list) else []
        taken = [category.get("label") for category in categories if isinstance(category, dict)]
        if not isinstance(label, str) or not label.strip() or label in taken or not isinstance(guidance, str):
            problems.append(
                f"먼저 묻는 질문(gate)의 stop에는 문항을 묻지 않고 마친 실시의 결과에 적을 말(label)이 있어야 함. 구분 이름과 겹치면 안 됨: {stop!r}"
            )
        if method != "category" or definition.get("supervised") is not True:
            problems.append(
                "먼저 묻는 질문(gate)은 위험 구분 채점(category)이고 상담사 옆에서만 실시하는(supervised) 검사에만 둠"
            )
    if own_options and method == "sum":
        problems.append("문항마다 보기가 다른 검사는 위험 구분 채점(category)만 지원함")
    if definition.get("interview_sheet") is not None:
        problems.extend(_interview_sheet_problems(definition))
    if method == "category":
        problems.extend(_category_problems(definition, numbers))
    elif method != "sum":
        problems.append(f"지원하지 않는 채점 방식: {method}")
    elif options and numbers:
        lowest, highest = unit_count * min(options), unit_count * max(options)
        if (scoring.get("min_score"), scoring.get("max_score")) != (lowest, highest):
            problems.append(
                f"점수 범위가 문항과 보기에 안 맞음: 정의 {scoring.get('min_score')}~{scoring.get('max_score')}, 계산 {lowest}~{highest} (채점 단위 {unit_count}개)"
            )
        # 구간은 최저점부터 최고점까지 빈틈없이 이어져야 한다
        expected_min = lowest
        for band in scoring.get("bands", []):
            if band.get("min") != expected_min or band.get("max", -1) < band.get("min", 0):
                problems.append(
                    f"구간이 끊기거나 겹침: {band.get('label')} {band.get('min')}~{band.get('max')} (이 구간은 {expected_min}부터 시작해야 함)"
                )
                break
            expected_min = band["max"] + 1
        else:
            if expected_min != highest + 1:
                problems.append(f"구간이 최고점 {highest}까지 닿지 않음")
        # 절단점. 추이 그래프의 기준선으로 쓴다
        cutoff = scoring.get("cutoff")
        if cutoff is not None and (not _is_int(cutoff) or not lowest <= cutoff <= highest):
            problems.append(f"절단점이 점수 범위 밖: {cutoff} ({lowest}~{highest})")

    for item in definition.get("items", []):
        if "reverse" in item and not isinstance(item["reverse"], bool):
            problems.append(f"{item.get('no')}번 문항의 역채점 표시는 참이나 거짓이어야 함: {item['reverse']!r}")
    flagged = {item.get("no") for item in definition.get("items", []) if item.get("crisis_flag")}
    ruled = set()
    for rule in _crisis_rules(definition):
        if rule.get("trigger") != "item_response":
            problems.append(f"모르는 위기 규칙: {rule.get('trigger')}")
            continue
        ruled.add(rule.get("item_no"))
        # 위기 응답 뒤에 이어서 할 면담 검사. 실제로 있는 검사인지는 파일을 모두 읽은 뒤 builtin_assessments에서 확인한다
        target = rule.get("next_interview")
        if "next_interview" in rule and (
            not isinstance(target, str) or not target.strip() or target == definition.get("id")
        ):
            problems.append(f"위기 규칙의 이어서 할 면담 검사(next_interview)는 다른 검사의 id여야 함: {target!r}")
        if rule.get("item_no") not in numbers:
            problems.append(f"위기 규칙의 문항이 검사에 없음: {rule.get('item_no')}")
        allowed = _option_values(definition, rule.get("item_no")) if rule.get("item_no") in numbers else set(options)
        if "values" in rule:  # 값 목록으로 정한 규칙. min_response와 함께 쓸 수 없다
            listed = rule["values"]
            if (
                not isinstance(listed, list)
                or not listed
                or not all(_is_int(v) for v in listed)
                or not set(listed) <= allowed
            ):
                problems.append(f"위기 규칙의 값이 {rule.get('item_no')}번 문항의 보기에 없음: {listed!r}")
            if "min_response" in rule:
                problems.append(f"위기 규칙에 values와 min_response를 함께 둘 수 없음: {rule.get('item_no')}번 문항")
        elif rule.get("min_response") not in allowed:
            problems.append(f"위기 규칙의 기준 값이 보기에 없음: {rule.get('min_response')}")
    if flagged != ruled:
        problems.append(f"문항의 crisis_flag {sorted(flagged)}와 위기 규칙의 문항 {sorted(ruled)}이 다름")

    # 건너뛴 문항의 처리 규칙. 계산 방법의 출처를 적어야 한다
    missing_rule = scoring.get("missing_rule")
    if missing_rule is not None:
        method = missing_rule.get("method") if isinstance(missing_rule, dict) else None
        if method not in ("none", "prorate"):
            problems.append(f"모르는 무응답 규칙: {method!r}")
        elif method == "prorate" and scoring.get("method") == "category":
            problems.append("위험 구분 채점에는 비례 환산(prorate)을 쓸 수 없음")
        elif method == "prorate":
            max_missing = missing_rule.get("max_missing")
            if not _is_int(max_missing) or not 1 <= max_missing < len(numbers):
                problems.append(f"무응답 규칙의 max_missing은 1 이상, 문항 수보다 작아야 함: {max_missing!r}")
            if missing_rule.get("rounding") != "half_up":
                problems.append(f"지원하지 않는 반올림: {missing_rule.get('rounding')!r} (half_up만)")
        if isinstance(missing_rule, dict) and not missing_rule.get("source"):
            problems.append("무응답 규칙엔 출처(source)가 있어야 함")

    if problems:
        raise DefinitionError(f"{definition.get('id')}: " + " / ".join(problems))


def check_item(definition: dict[str, Any], no: Any) -> None:
    """검사에 있는 문항 번호인지 확인한다."""
    if not _is_int(no) or no not in [item["no"] for item in definition["items"]]:
        raise InvalidResponses(f"검사에 없는 문항: {no!r}")


def check_answer(definition: dict[str, Any], no: Any, value: Any) -> None:
    """응답 하나가 검사 정의와 맞는지 확인한다."""
    check_item(definition, no)
    if not _is_int(value) or value not in _option_values(definition, no):
        raise InvalidResponses(f"{no}번 문항의 응답이 보기에 없음: {value!r}")


ADMINISTRATION_MODES = ("onscreen", "paper")


def administration_modes(definition: dict[str, Any]) -> list[str]:
    """쓸 수 있는 실시 방식. 정의에 administration이 없으면 화면과 종이 모두 쓸 수 있다."""
    modes = definition.get("administration")
    if not isinstance(modes, list) or not modes:
        return list(ADMINISTRATION_MODES)
    return [mode for mode in ADMINISTRATION_MODES if mode in modes]


def scoring_method(definition: dict[str, Any]) -> str | None:
    """채점 방식. "sum" 또는 "category"."""
    return definition.get("scoring", {}).get("method")


def options_of(definition: dict[str, Any], no: int) -> list[dict[str, Any]]:
    """문항의 보기. 따로 정한 보기가 없으면 공통 보기(scale)를 쓴다."""
    item = next((item for item in definition.get("items", []) if item.get("no") == no), None)
    own = item.get("options") if item is not None else None
    return own if isinstance(own, list) and own else definition["scale"]


def _option_values(definition: dict[str, Any], no: int) -> set:
    return {option.get("value") for option in options_of(definition, no) if isinstance(option, dict)}


def is_risk_answer(definition: dict[str, Any], no: int, value: int) -> bool:
    """위험 구분을 높이는 응답인지. 원판 P4 양식의 음영 칸에 해당한다."""
    if scoring_method(definition) != "category":
        return False
    return any(
        condition["item_no"] == no and value in condition["values"]
        for category in definition["scoring"].get("categories", [])
        for condition in category.get("any") or []
    )


def category_guidance(definition: dict[str, Any], label: str | None) -> str | None:
    """위험 구분의 안내 문구."""
    stop = (definition.get("gate") or {}).get("stop") or {}
    if label is not None and stop.get("label") == label:
        return stop.get("guidance")
    for category in definition.get("scoring", {}).get("categories", []):
        if category.get("label") == label:
            return category.get("guidance")
    return None


def next_interview_of(definition: dict[str, Any], no: int | None) -> str | None:
    """문항의 위기 규칙에 적힌 면담 검사의 id."""
    for rule in _crisis_rules(definition):
        if rule.get("item_no") == no and isinstance(rule.get("next_interview"), str):
            return rule["next_interview"]
    return None


def next_interviews(definition: dict[str, Any]) -> list[str]:
    """위기 규칙에 적힌 모든 면담 검사의 id."""
    return [rule["next_interview"] for rule in _crisis_rules(definition) if isinstance(rule.get("next_interview"), str)]


def is_supervised(definition: dict[str, Any]) -> bool:
    """상담사 옆에서만 실시하는 검사인지.

    사용 조건이 상담사와 마주한 자리까지인 검사가 있다. 다른 기기와 학급 실시를 막을 때 쓴다.
    """
    return definition.get("supervised") is True


def is_crisis_item(definition: dict[str, Any], no: int) -> bool:
    """위기 규칙이 있는 문항인지(예: PHQ-A 9번)."""
    return any(rule.get("item_no") == no for rule in _crisis_rules(definition))


def item_score(definition: dict[str, Any], no: int, value: int) -> int:
    """문항 점수. 역채점 문항은 보기의 최솟값 + 최댓값 - 응답으로 계산한다."""
    item = next((item for item in definition["items"] if item["no"] == no), None)
    if item is not None and item.get("reverse") is True:
        values = [option["value"] for option in options_of(definition, no)]
        return min(values) + max(values) - value
    return value


def is_crisis_answer(definition: dict[str, Any], no: int, value: int) -> bool:
    """응답 하나가 위기 규칙에 걸리는지. 총점이나 역채점과 상관없이 학생이 고른 값으로 본다."""
    for rule in _crisis_rules(definition):
        if rule.get("trigger") != "item_response":
            raise DefinitionError(f"모르는 위기 규칙: {rule.get('trigger')}")
        if rule["item_no"] != no:
            continue
        if "values" in rule:  # 낮은 값이 위험한 문항은 값 목록으로 정한다
            if value in rule["values"]:
                return True
        elif value >= rule["min_response"]:
            return True
    return False


def check_gate_answer(definition: dict[str, Any], value: Any) -> None:
    """먼저 묻는 질문의 응답을 확인한다."""
    if definition.get("gate") is None:
        raise InvalidResponses("먼저 묻는 질문이 없는 검사입니다.")
    if not _is_int(value) or value not in [option["value"] for option in definition["scale"]]:
        raise InvalidResponses(f"먼저 묻는 질문의 응답이 보기에 없음: {value!r}")


def gate_stopped(definition: dict[str, Any], responses: list[dict[str, Any]] | None) -> bool:
    """먼저 묻는 질문에서 끝난 실시인지."""
    gate = definition.get("gate")
    saved = next((entry for entry in (responses or []) if entry.get("no") == GATE_NO), None)
    return gate is not None and saved is not None and saved.get("value") not in gate["continue_values"]


def _split_gate(definition: dict[str, Any], responses: Any) -> tuple[int, list[Any]]:
    """먼저 묻는 질문의 응답을 떼어 낸다. (응답 값, 나머지 응답)을 돌려준다.

    응답이 없으면 문항을 물었어야 하는지 알 수 없어 채점하지 않는다.
    """
    if not isinstance(responses, list):
        raise InvalidResponses("응답은 문항별 목록이어야 합니다.")
    mine = [response for response in responses if isinstance(response, dict) and response.get("no") == GATE_NO]
    rest = [response for response in responses if not (isinstance(response, dict) and response.get("no") == GATE_NO)]
    if len(mine) != 1:
        raise InvalidResponses("먼저 묻는 질문의 응답이 빠짐" if not mine else "먼저 묻는 질문의 응답이 두 번 들어옴")
    check_gate_answer(definition, mine[0].get("value"))
    return mine[0]["value"], rest


def _checked_values(
    definition: dict[str, Any], responses: Any, partial: bool = False
) -> tuple[dict[int, int], list[int]]:
    """응답을 확인해 ({문항 번호: 값}, [건너뛴 문항])으로 나눈다."""
    if not isinstance(responses, list):
        raise InvalidResponses("응답은 문항별 목록이어야 합니다.")
    numbers = [item["no"] for item in definition["items"]]

    values: dict[int, int] = {}
    skipped: list[int] = []
    seen: set[int] = set()  # 값이 틀린 문항도 넣는다. 빠진 문항과 구분하기 위해서다
    problems: list[str] = []
    for response in responses:
        no = response.get("no") if isinstance(response, dict) else None
        value = response.get("value") if isinstance(response, dict) else None
        if not _is_int(no) or no not in numbers:
            problems.append(f"검사에 없는 문항: {no!r}")
            continue
        if no in seen:
            problems.append(f"같은 문항이 두 번 들어옴: {no}번")
            continue
        seen.add(no)
        if response.get("skipped") is True:  # 건너뛴 문항에 값이 함께 오면 어느 쪽인지 알 수 없다
            if "value" in response:
                problems.append(f"{no}번 문항: 건너뜀과 응답 값이 함께 있음")
            else:
                skipped.append(no)
            continue
        if not _is_int(value) or value not in _option_values(definition, no):
            problems.append(f"{no}번 문항의 응답이 보기에 없음: {value!r}")
            continue
        values[no] = value

    missing = [no for no in numbers if no not in seen]
    if missing and not partial:
        problems.append("응답이 빠진 문항: " + ", ".join(f"{no}번" for no in missing))
    if problems:
        raise InvalidResponses(" / ".join(problems))
    return values, sorted(skipped)


def _is_int(value: Any) -> bool:
    """정수인지. bool은 int의 하위 타입이라 따로 막는다."""
    return isinstance(value, int) and not isinstance(value, bool)


def _units(definition: dict[str, Any]) -> list[list[int]]:
    """채점 단위. group이 같은 문항은 한 목록으로 묶는다."""
    units: list[list[int]] = []
    by_group: dict[str, list[int]] = {}
    for item in definition.get("items", []):
        group = item.get("group")
        if isinstance(group, str) and group.strip():
            if group not in by_group:
                by_group[group] = []
                units.append(by_group[group])
            by_group[group].append(item.get("no"))
        else:
            units.append([item.get("no")])
    return units


def counted_items(definition: dict[str, Any], item_scores: dict[int, int]) -> list[int]:
    """총점에 점수가 들어간 문항 번호.

    묶음에서는 가장 높은 점수 하나만 센다. CATS-2 원판의 'Only count the highest score' 규칙이다.
    """
    counted: list[int] = []
    for numbers in _units(definition):
        answered = [no for no in numbers if no in item_scores]
        if answered:
            best = max(item_scores[no] for no in answered)
            counted.append(next(no for no in answered if item_scores[no] == best))
    return counted


def _unit_scores(definition: dict[str, Any], item_scores: dict[int, int]) -> list[int]:
    """총점에 들어간 점수(단위마다 하나)."""
    return [item_scores[no] for no in counted_items(definition, item_scores)]


def _total(definition: dict[str, Any], item_scores: dict[int, int]) -> int:
    method = definition["scoring"]["method"]
    if method != "sum":
        raise DefinitionError(f"지원하지 않는 채점 방식: {method}")
    return sum(_unit_scores(definition, item_scores))


def _total_with_missing(
    definition: dict[str, Any], item_scores: dict[int, int], skipped: list[int]
) -> tuple[int | None, bool]:
    """(총점, 환산 여부). 건너뛴 문항이 있으면 missing_rule을 따른다.

    규칙이 없거나 none이면 총점을 내지 않고, prorate면 max_missing개까지 비례 환산한다.
    """
    if not skipped:
        return _total(definition, item_scores), False
    rule = definition["scoring"].get("missing_rule") or {"method": "none"}
    if rule["method"] != "prorate" or len(skipped) > rule["max_missing"]:
        return None, False
    return _prorated(definition, item_scores), True


def _prorated(definition: dict[str, Any], item_scores: dict[int, int]) -> int:
    """비례 환산한 총점. (답한 단위의 합 × 전체 단위 수) ÷ 답한 단위 수, 0.5는 올림.

    float로는 13.5가 13.4999가 될 수 있고, round()는 0.5를 짝수 쪽으로 보내서 구간 경계의 결과가 달라진다.
    그래서 Fraction으로 계산한다.
    """
    answered = _unit_scores(definition, item_scores)
    exact = Fraction(sum(answered) * len(_units(definition)), len(answered))
    return math.floor(exact + Fraction(1, 2))


def _category(definition: dict[str, Any], values: dict[int, int]) -> dict[str, Any] | None:
    """위험 구분을 정한다. 무거운 구분부터 보고 조건(any) 가운데 하나라도 맞으면 그 구분이다.

    맞지 않았는데 조건에 답하지 않은 문항이 있으면 None. 더 무거운 구분일 수 있기 때문이다.
    """
    for category in definition["scoring"]["categories"]:
        conditions = category.get("any")
        if conditions is None:
            return category
        if any(
            condition["item_no"] in values and values[condition["item_no"]] in condition["values"]
            for condition in conditions
        ):
            return category
        if any(condition["item_no"] not in values for condition in conditions):
            return None
    return None


def _interview_sheet_problems(definition: dict[str, Any]) -> list[str]:
    """면담 검사지에 찍을 글(interview_sheet)을 확인한다."""
    sheet = definition["interview_sheet"]
    if not isinstance(sheet, dict):
        return ["면담 검사지(interview_sheet)는 글 묶음이어야 함"]
    problems = []
    if definition.get("interview") is not True or not isinstance(definition.get("gate"), dict):
        problems.append("면담 검사지는 면담형(interview)이고 먼저 묻는 질문(gate)이 있는 검사에만 둠")
    empty = [key for key in ("title", "gate_note") if not isinstance(sheet.get(key), str) or not sheet[key].strip()]
    if empty:
        problems.append(f"면담 검사지에 비어 있는 글이 있음: {empty}")
    return problems


def _category_problems(definition: dict[str, Any], numbers: list) -> list[str]:
    """위험 구분 채점의 정의를 확인한다."""
    problems: list[str] = []
    scoring = definition.get("scoring", {})
    categories = scoring.get("categories")
    if (
        not isinstance(categories, list)
        or len(categories) < 2
        or not all(isinstance(category, dict) for category in categories)
    ):
        return ["위험 구분(categories)은 둘 이상이어야 함"]
    labels = [category.get("label") for category in categories]
    if not all(isinstance(label, str) and label.strip() for label in labels) or len(set(labels)) != len(labels):
        problems.append(f"위험 구분의 이름은 비어 있지 않고 서로 달라야 함: {labels}")
    for index, category in enumerate(categories):
        conditions = category.get("any")
        if index == len(categories) - 1:
            if conditions is not None:
                problems.append("마지막 위험 구분에는 조건(any)을 두지 않음: 나머지 전부를 받는다")
            continue
        if not isinstance(conditions, list) or not conditions:
            problems.append(f"위험 구분 '{category.get('label')}'에 조건(any)이 없음: 마지막 구분만 조건이 없다")
            continue
        for condition in conditions:
            no = condition.get("item_no") if isinstance(condition, dict) else None
            listed = condition.get("values") if isinstance(condition, dict) else None
            if no not in numbers:
                problems.append(f"위험 구분 '{category.get('label')}'의 조건이 가리키는 문항이 검사에 없음: {no!r}")
            elif not isinstance(listed, list) or not listed or not set(listed) <= _option_values(definition, no):
                problems.append(
                    f"위험 구분 '{category.get('label')}'의 조건 값이 {no}번 문항의 보기에 없음: {listed!r}"
                )
    for key in ("min_score", "max_score", "bands", "cutoff"):
        if scoring.get(key) is not None:
            problems.append(f"위험 구분 채점에는 {key}를 두지 않음")
    if any(item.get("reverse") or item.get("group") for item in definition.get("items", [])):
        problems.append("위험 구분 채점에는 역채점과 묶음을 쓰지 않음")
    return problems


def _band(definition: dict[str, Any], total: int) -> dict[str, Any]:
    for band in definition["scoring"]["bands"]:
        if band["min"] <= total <= band["max"]:
            return band
    raise DefinitionError(f"{definition.get('id')}: 총점 {total}에 맞는 구간이 없음")


def _crisis_rules(definition: dict[str, Any]) -> list[dict[str, Any]]:
    """위기 규칙 목록. 규칙이 하나면 목록으로 감싼다."""
    rule = definition.get("crisis_rule")
    if rule is None:
        return []
    return rule if isinstance(rule, list) else [rule]


def _crisis_items(definition: dict[str, Any], values: dict[int, int]) -> list[int]:
    """위기 규칙에 걸린 문항 번호."""
    return [no for no in sorted(values) if is_crisis_answer(definition, no, values[no])]
