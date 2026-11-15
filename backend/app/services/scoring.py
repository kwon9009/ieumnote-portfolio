"""검사 채점 엔진 — 검사 정의(data/assessments/*.json) + 학생 응답 → 총점 · 구간 · 위기 여부.

순수 함수로 만든다: DB · 현재 시각 · 네트워크를 건드리지 않고, 받은 것만으로 계산한다.
  - 같은 입력이면 언제나 같은 결과 → 테스트가 쉽다
  - 종이 입력, 화면 실시, 다른 기기, 학급 실시가 모두 이 함수를 쓴다 → 실시 방식에 따라 점수가 달라질 수 없다
  - 점수와 위기 판단은 이 코드가 정한다 → AI는 점수에 손대지 못한다 (DEV_FLOW 2-2, 결정 98)

채점 단위(F19-a, 결정 95): 보통은 문항 하나가 단위 하나다. 정의의 문항에 group(묶음 이름)이 있으면 같은 이름의 문항들이 단위 하나이고
그 가운데 가장 높은 점수만 센다 — CATS-2의 9번(진술 넷) · 10번 · 15번처럼 원판이 "Only count the highest score"라고 정한 문항.
화면과 종이 입력은 진술마다 따로 묻고(문항 번호도 따로), 총점만 묶어서 센다.
결과 화면은 묶음에서 총점에 들어간 진술 한 줄에만 점수를 적고 나머지는 괄호로 보인다(counted_items, F19-b).

위험 구분 채점(F23-a, P4 Screener): 점수를 더하지 않고 응답의 조합으로 구분 하나를 정하는 검사가 있다(scoring.method가 "category").
총점은 없고(None) 구분 이름이 band_label에 들어간다. 문항마다 보기가 다를 수 있고(item.options, 없으면 공통 보기 scale),
위기 규칙은 기준 값 이상(min_response) 말고도 값 목록(values)으로 걸 수 있다(P4의 4번은 '아니요'가 위험 응답이다).

먼저 묻는 질문(gate, F23-e, P4 Screener): 번호 없이 문항보다 먼저 묻는 질문이 있는 검사가 있다. 그 응답은 응답 목록에 번호 0(GATE_NO)으로 담는다.
이어서 묻는 보기(continue_values)가 아니면 문항을 묻지 않고 마친다. 그 실시도 기록으로 남긴다(요구 사항 2026-11-16):
총점과 위험 구분은 없고, band_label에는 그 응답을 적은 말(gate.stop.label)이 들어간다.
"""
import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any


class InvalidResponses(ValueError):
    """응답이 검사 정의와 맞지 않는다 → 채점을 거부한다.
    틀린 점수가 조용히 저장되는 것이 이 제품에서 가장 나쁜 실패라서, 애매하면 계산하지 않는다."""


class DefinitionError(ValueError):
    """검사 정의(JSON) 자체가 잘못됐다 — 학생 응답이 아니라 우리 쪽 실수."""


GATE_NO = 0  # 먼저 묻는 질문(gate)의 응답을 응답 목록에 담는 번호. 문항 번호는 1부터라 겹치지 않는다


@dataclass(frozen=True)
class ScoreResult:
    total: int | None  # 총점. 건너뛴 문항이 있으면 검사의 무응답 규칙대로 — 환산하거나, 규칙 밖이면 None (산출 불가)
    band_label: str | None  # 구간 이름 (예: "중간 수준"). 총점이 없으면 None
    band_guidance: str | None  # 구간 안내 (상담사용, 예: "상담 개입 검토"). 총점이 없으면 None
    crisis: bool  # 위기 규칙이 하나라도 걸렸는가 — 총점과 상관없다 (답한 문항으로 본다)
    crisis_items: list[int]  # 위기 규칙에 걸린 문항 번호 (예: [9])
    item_scores: dict[int, int]  # 문항 번호 → 점수 (답한 문항만, 결과 화면의 문항별 점수)
    skipped_items: list[int]  # 학생이 건너뛴 문항 번호 — 답하지 않은 것도 정보다 (2-4 ②-b)
    prorated: bool  # 건너뛴 문항이 있어 총점을 비례 환산했는가 — 결과 화면에 '환산'이라고 꼭 표시한다 (2-4 ②-c)


def score(definition: dict[str, Any], responses: list[dict[str, Any]]) -> ScoreResult:
    """응답을 채점한다. 응답은 [{"no": 1, "value": 2}, {"no": 9, "skipped": true}, ...] 모양 (다른 칸, 예: "note"는 무시한다).
    모든 문항이 '답함' 또는 '건너뜀'이어야 한다 — 아예 빠진 문항(아직 안 본 문항)이 있으면 거부한다."""
    gate = definition.get("gate")
    if gate is not None:  # 먼저 묻는 질문이 있는 검사 (F23-e): 그 응답을 떼어 내고 본다
        answer, responses = _split_gate(definition, responses)
        if answer not in gate["continue_values"]:
            # 문항을 묻지 않고 마친 실시: 구분하지 않고 그 응답을 적은 말을 결과로 둔다.
            # 답을 바꾸기 전에 저장된 문항 응답이 남아 있을 수 있어 있는 것만 확인하고, 위기 응답은 그대로 본다
            values, skipped = _checked_values(definition, responses, partial=True)
            crisis_items = _crisis_items(definition, values)
            stop = gate["stop"]
            return ScoreResult(total=None, band_label=stop["label"], band_guidance=stop.get("guidance", ""), crisis=bool(crisis_items),
                               crisis_items=crisis_items, item_scores={}, skipped_items=skipped, prorated=False)
    values, skipped = _checked_values(definition, responses)  # {문항 번호: 응답 값}, [건너뛴 문항]
    crisis_items = _crisis_items(definition, values)  # 답한 문항으로 판단 — 건너뛴 위기 문항은 저장 단계에서 따로 알린다
    if scoring_method(definition) == "category":  # 위험 구분 채점(F23-a): 총점과 문항 점수가 없다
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
    """검사 정의가 앞뒤가 맞는지 확인한다. 문제가 있으면 전부 모아 DefinitionError로 알린다.
    (검사를 DB에 올리기 전 · 테스트에서 쓴다)"""
    problems: list[str] = []
    numbers = [item.get("no") for item in definition.get("items", [])]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append(f"문항 번호는 1부터 빠짐없이 이어져야 함: {numbers}")
    options = [option.get("value") for option in definition.get("scale", [])]
    if not options or not all(_is_int(v) for v in options) or len(set(options)) != len(options):
        problems.append(f"보기 값은 겹치지 않는 정수여야 함: {options}")
    # 묶음(group, F19-a): 이름은 빈칸 아닌 글자, 한 묶음에 문항 둘 이상 — 하나뿐이면 묶을 까닭이 없다(오타일 가능성)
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
            problems.append(f"묶음 '{name}'에 문항이 {members} 하나뿐. 묶음은 둘 이상이어야 한다(가장 높은 점수 하나만 센다)")
    unit_count = len(_units(definition))  # 채점 단위 수 — 묶음은 하나로

    scoring = definition.get("scoring", {})
    method = scoring.get("method")
    # 문항마다의 보기(F23-a): 값은 겹치지 않는 정수, 이름은 빈칸 아닌 글자, 둘 이상. 학생 화면은 그 문항의 보기를 그린다(F23-e). 사진으로 읽는 인쇄용 검사지는 공통 보기 하나만 그리므로 이런 검사에는 만들지 않는다(is_printable)
    own_options = [item for item in definition.get("items", []) if item.get("options") is not None]
    for item in own_options:
        own = item["options"] if isinstance(item["options"], list) else []
        own_values = [option.get("value") if isinstance(option, dict) else None for option in own]
        named = all(isinstance(option, dict) and isinstance(option.get("label"), str) and option["label"].strip() for option in own)
        if len(own) < 2 or not all(_is_int(v) for v in own_values) or len(set(own_values)) != len(own_values) or not named:
            problems.append(f"{item.get('no')}번 문항의 보기는 겹치지 않는 정수 값과 이름이 둘 이상이어야 함: {own_values}")
    # 덧붙여 적는 말의 물음(followup, F23-a): 그 문항의 보기 값 가운데 몇을 골랐을 때 물음(label) 아래에 한 줄을 적는다(P4의 '어떻게요?', '무엇인가요?')
    for item in definition.get("items", []):
        followup = item.get("followup")
        if followup is None:
            continue
        listed = followup.get("values") if isinstance(followup, dict) else None
        label = followup.get("label") if isinstance(followup, dict) else None
        if (not isinstance(listed, list) or not listed or not set(listed) <= _option_values(definition, item.get("no"))
                or not isinstance(label, str) or not label.strip()):
            problems.append(f"{item.get('no')}번 문항의 덧붙이는 말(followup)은 그 문항의 보기 값 목록과 물음이 있어야 함: {followup!r}")
    # 상담사 옆에서만 실시하는 검사(supervised, F23-e): 화면 실시는 되지만 다른 기기(코드)와 학급 실시는 열 수 없다.
    # 학생에게 보이는 안내문(instruction_self)은 화면 실시의 학생 화면에만 쓴다. 없으면 instruction을 그대로 보인다
    if "supervised" in definition and not isinstance(definition["supervised"], bool):
        problems.append(f"상담사 옆에서만 실시하는지(supervised)는 참 또는 거짓이어야 함: {definition['supervised']!r}")
    if "instruction_self" in definition and not isinstance(definition["instruction_self"], str):
        problems.append("학생에게 보이는 안내문(instruction_self)은 글이어야 함. 빈 글이면 학생 화면에 안내문을 두지 않는다")
    # 먼저 묻는 질문(gate, F23-e): 번호 없이 문항보다 먼저 묻는다(P4의 "자신을 실제로 해치려는 생각을 한 적이 있습니까?"). 공통 보기로 답한다.
    # 이어서 문항을 묻는 보기 값(continue_values)이 아니면 거기서 마친다. 그 실시도 기록으로 남기므로 결과에 적을 말(stop.label)과 안내 글(stop.guidance)이 있어야 한다.
    # 원판에는 그 경우의 위험 구분이 없어서 구분 이름과 겹치지 않는 말이어야 한다.
    # 위험 구분 채점이고 상담사 옆에서만 실시하는 검사에만 둔다: 다른 기기와 학급 실시의 주소에는 이 질문의 응답을 받는 곳이 없다
    gate = definition.get("gate")
    if gate is not None:
        text = gate.get("text") if isinstance(gate, dict) else None
        passing = gate.get("continue_values") if isinstance(gate, dict) else None
        if (not isinstance(text, str) or not text.strip() or not isinstance(passing, list) or not passing
                or not all(_is_int(value) for value in passing) or not set(passing) < set(options)):
            problems.append(f"먼저 묻는 질문(gate)에는 글과, 이어서 문항을 묻는 보기 값(continue_values)이 있어야 함. 값은 공통 보기의 일부여야 함: {gate!r}")
        stop = gate.get("stop") if isinstance(gate, dict) else None
        label = stop.get("label") if isinstance(stop, dict) else None
        guidance = stop.get("guidance", "") if isinstance(stop, dict) else None
        categories = scoring.get("categories") if isinstance(scoring.get("categories"), list) else []
        taken = [category.get("label") for category in categories if isinstance(category, dict)]
        if not isinstance(label, str) or not label.strip() or label in taken or not isinstance(guidance, str):
            problems.append(f"먼저 묻는 질문(gate)의 stop에는 문항을 묻지 않고 마친 실시의 결과에 적을 말(label)이 있어야 함. 구분 이름과 겹치면 안 됨: {stop!r}")
        if method != "category" or definition.get("supervised") is not True:
            problems.append("먼저 묻는 질문(gate)은 위험 구분 채점(category)이고 상담사 옆에서만 실시하는(supervised) 검사에만 둠")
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
            problems.append(f"점수 범위가 문항과 보기에 안 맞음: 정의 {scoring.get('min_score')}~{scoring.get('max_score')}, 계산 {lowest}~{highest} (채점 단위 {unit_count}개)")
        # 구간은 최저점부터 최고점까지 빈틈도 겹침도 없어야 한다 → 어떤 총점이든 구간이 딱 하나
        expected_min = lowest
        for band in scoring.get("bands", []):
            if band.get("min") != expected_min or band.get("max", -1) < band.get("min", 0):
                problems.append(f"구간이 끊기거나 겹침: {band.get('label')} {band.get('min')}~{band.get('max')} (이 구간은 {expected_min}부터 시작해야 함)")
                break
            expected_min = band["max"] + 1
        else:
            if expected_min != highest + 1:
                problems.append(f"구간이 최고점 {highest}까지 닿지 않음")
        # 절단점(개입 검토 기준): 추이 그래프(4-3)의 기준선. 있으면 점수 범위 안의 정수여야 한다 — 출처는 cutoff_note에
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
        # 이어서 할 면담 검사(next_interview, F23-c): 다른 검사의 id. 그 검사가 있고 면담형인지는 정의 파일을 모두 읽은 뒤에 본다(builtin_assessments)
        target = rule.get("next_interview")
        if "next_interview" in rule and (not isinstance(target, str) or not target.strip() or target == definition.get("id")):
            problems.append(f"위기 규칙의 이어서 할 면담 검사(next_interview)는 다른 검사의 id여야 함: {target!r}")
        if rule.get("item_no") not in numbers:
            problems.append(f"위기 규칙의 문항이 검사에 없음: {rule.get('item_no')}")
        allowed = _option_values(definition, rule.get("item_no")) if rule.get("item_no") in numbers else set(options)
        if "values" in rule:  # 값 목록으로 거는 규칙(F23-a): 그 문항의 보기 안의 값만, min_response와 같이 쓰지 않는다
            listed = rule["values"]
            if not isinstance(listed, list) or not listed or not all(_is_int(v) for v in listed) or not set(listed) <= allowed:
                problems.append(f"위기 규칙의 값이 {rule.get('item_no')}번 문항의 보기에 없음: {listed!r}")
            if "min_response" in rule:
                problems.append(f"위기 규칙에 values와 min_response를 함께 둘 수 없음: {rule.get('item_no')}번 문항")
        elif rule.get("min_response") not in allowed:
            problems.append(f"위기 규칙의 기준 값이 보기에 없음: {rule.get('min_response')}")
    if flagged != ruled:
        problems.append(f"문항의 crisis_flag {sorted(flagged)}와 위기 규칙의 문항 {sorted(ruled)}이 다름")

    # 무응답 규칙(2-4 ②-c): 없으면 '환산 안 함'. 있으면 출처를 반드시 적는다 — 왜 그렇게 계산하는지 남기려고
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
    """검사에 있는 문항 번호인가 (건너뛰기를 저장할 때도). 아니면 InvalidResponses — score()와 같은 문구."""
    if not _is_int(no) or no not in [item["no"] for item in definition["items"]]:
        raise InvalidResponses(f"검사에 없는 문항: {no!r}")


def check_answer(definition: dict[str, Any], no: Any, value: Any) -> None:
    """응답 하나를 확인한다 (문항마다 저장할 때, 2-4 ②). 틀리면 InvalidResponses — score()와 같은 문구."""
    check_item(definition, no)
    if not _is_int(value) or value not in _option_values(definition, no):
        raise InvalidResponses(f"{no}번 문항의 응답이 보기에 없음: {value!r}")


ADMINISTRATION_MODES = ("onscreen", "paper")   # 화면(+ 다른 기기 · 학급) · 종이(면담) — 정의의 administration이 고른다


def administration_modes(definition: dict[str, Any]) -> list[str]:
    """허용 실시 방식 (F18-c, 결정 89): 정의의 administration 목록 — 없거나 비면 화면 · 종이 둘 다. 'onscreen'엔 다른 기기 · 학급 실시가 딸려 간다,
    'paper'는 종이에 답한 것을 상담사가 입력(면담형 선별도 여기). 성인용 · 면담형 검사(PC-PTSD-5)는 paper만."""
    modes = definition.get("administration")
    if not isinstance(modes, list) or not modes:
        return list(ADMINISTRATION_MODES)
    return [mode for mode in ADMINISTRATION_MODES if mode in modes]


def scoring_method(definition: dict[str, Any]) -> str | None:
    """채점 방식: "sum"(문항 점수의 합과 구간) 또는 "category"(응답의 조합으로 정하는 위험 구분, F23-a)."""
    return definition.get("scoring", {}).get("method")


def options_of(definition: dict[str, Any], no: int) -> list[dict[str, Any]]:
    """문항의 보기 (F23-a): 문항에 options가 있으면 그것, 없으면 검사의 공통 보기(scale).
    P4 Screener의 3번처럼 한 문항만 보기가 다른 검사가 있다. 응답 확인, 보기 이름, 위기 규칙 확인이 모두 이 함수로 보기를 읽는다."""
    item = next((item for item in definition.get("items", []) if item.get("no") == no), None)
    own = item.get("options") if item is not None else None
    return own if isinstance(own, list) and own else definition["scale"]


def _option_values(definition: dict[str, Any], no: int) -> set:
    return {option.get("value") for option in options_of(definition, no) if isinstance(option, dict)}


def is_risk_answer(definition: dict[str, Any], no: int, value: int) -> bool:
    """위험 구분 채점에서 이 응답이 구분을 올리는 응답인가 (F23-a): 어느 구분의 조건에든 그 문항의 그 값이 있으면 참.
    원판 P4 양식의 음영 칸("Shaded (Risk) Response")이다. 결과 화면이 문항마다 '위험 응답'을 적는 데 쓴다. 점수를 더하는 채점에서는 늘 거짓."""
    if scoring_method(definition) != "category":
        return False
    return any(condition["item_no"] == no and value in condition["values"]
               for category in definition["scoring"].get("categories", []) for condition in category.get("any") or [])


def category_guidance(definition: dict[str, Any], label: str | None) -> str | None:
    """위험 구분 채점에서 구분 이름의 안내 글 (결과 화면의 '권고'). 구분이 없으면(답하지 않은 문항이 있으면) None."""
    stop = (definition.get("gate") or {}).get("stop") or {}
    if label is not None and stop.get("label") == label:  # 먼저 묻는 질문에서 마친 실시 (F23-e): 구분이 아니라 그 응답을 적은 말이다
        return stop.get("guidance")
    for category in definition.get("scoring", {}).get("categories", []):
        if category.get("label") == label:
            return category.get("guidance")
    return None


def next_interview_of(definition: dict[str, Any], no: int | None) -> str | None:
    """그 문항의 위기 응답 뒤에 이어서 할 면담 검사의 id (F23-c). 위기 규칙에 next_interview가 적혀 있을 때만.
    PHQ-A와 PHQ-9의 9번(자해 생각)에 P4 Screener를 적어 두었다. P4의 원 논문은 자해 생각을 묻는 질문에 '예'라고 답한 사람에게 네 가지를 이어서 물었다."""
    for rule in _crisis_rules(definition):
        if rule.get("item_no") == no and isinstance(rule.get("next_interview"), str):
            return rule["next_interview"]
    return None


def next_interviews(definition: dict[str, Any]) -> list[str]:
    """위기 규칙이 가리키는 면담 검사의 id들 (F23-c). 정의 파일을 모두 읽은 뒤 그 검사가 있는지 확인하는 데 쓴다."""
    return [rule["next_interview"] for rule in _crisis_rules(definition) if isinstance(rule.get("next_interview"), str)]


def is_supervised(definition: dict[str, Any]) -> bool:
    """상담사 옆에서만 실시하는 검사인가 (F23-e, P4 Screener). 화면 실시는 상담사의 PC에서 학생이 직접 답하는 것까지만 된다.
    다른 기기에서 여는 코드와 학급 실시는 서버가 거절한다. 저자의 허락이 상담사와 일대일로 마주한 자리까지이기 때문이다."""
    return definition.get("supervised") is True


def is_crisis_item(definition: dict[str, Any], no: int) -> bool:
    """위기 규칙이 걸린 문항인가 (예: PHQ-A 9번). 이 문항을 건너뛰면 상담사에게 '확인 권장'을 알린다 (2-4 ②-b)."""
    return any(rule.get("item_no") == no for rule in _crisis_rules(definition))


def item_score(definition: dict[str, Any], no: int, value: int) -> int:
    """문항 하나의 점수. 역채점 문항(item.reverse, 등록 검사 F11)은 보기의 최소+최대−응답, 아니면 응답 값 그대로 — 하위척도는 아직 없다.
    채점(score)과 상담사용 결과(2-4 ③)가 이 함수를 같이 쓴다 — 문항 점수 매기는 곳이 한 군데이도록.
    위기 규칙은 역채점과 상관없이 학생이 고른 값 그대로 본다(is_crisis_answer)."""
    item = next((item for item in definition["items"] if item["no"] == no), None)
    if item is not None and item.get("reverse") is True:
        values = [option["value"] for option in options_of(definition, no)]
        return min(values) + max(values) - value
    return value


def is_crisis_answer(definition: dict[str, Any], no: int, value: int) -> bool:
    """응답 하나가 위기 규칙에 걸리는가. 총점과 상관없이 그 문항 하나만 본다 (예: PHQ-A 9번이 1 이상이면 위기).
    채점(score)과 문항마다 저장(2-4 ②)이 이 함수 하나를 같이 쓴다 — 위기 판단이 두 군데로 갈라지지 않게."""
    for rule in _crisis_rules(definition):
        if rule.get("trigger") != "item_response":
            raise DefinitionError(f"모르는 위기 규칙: {rule.get('trigger')}")
        if rule["item_no"] != no:
            continue
        if "values" in rule:  # 값 목록(F23-a): 낮은 값이 위험 응답인 문항(P4의 4번 '아니요')
            if value in rule["values"]:
                return True
        elif value >= rule["min_response"]:
            return True
    return False


def check_gate_answer(definition: dict[str, Any], value: Any) -> None:
    """먼저 묻는 질문의 응답 하나를 확인한다(저장할 때와 채점할 때). 그런 질문이 없는 검사이거나 공통 보기에 없는 값이면 InvalidResponses."""
    if definition.get("gate") is None:
        raise InvalidResponses("먼저 묻는 질문이 없는 검사입니다.")
    if not _is_int(value) or value not in [option["value"] for option in definition["scale"]]:
        raise InvalidResponses(f"먼저 묻는 질문의 응답이 보기에 없음: {value!r}")


def gate_stopped(definition: dict[str, Any], responses: list[dict[str, Any]] | None) -> bool:
    """먼저 묻는 질문에서 마치는 실시인가: 그 질문에 이어서 묻는 보기가 아닌 답이 저장돼 있다. 결과 화면이 문항 줄에 '묻지 않음'을 적는 데 쓴다."""
    gate = definition.get("gate")
    saved = next((entry for entry in (responses or []) if entry.get("no") == GATE_NO), None)
    return gate is not None and saved is not None and saved.get("value") not in gate["continue_values"]


def _split_gate(definition: dict[str, Any], responses: Any) -> tuple[int, list[Any]]:
    """응답 목록에서 먼저 묻는 질문의 응답(번호 0)을 떼어 낸다. (그 응답 값, 나머지 응답)을 돌려준다.
    그 응답이 없거나 보기에 없는 값이면 InvalidResponses: 문항을 물어야 했는지 알 수 없어 채점하지 않는다."""
    if not isinstance(responses, list):
        raise InvalidResponses("응답은 문항별 목록이어야 합니다.")
    mine = [response for response in responses if isinstance(response, dict) and response.get("no") == GATE_NO]
    rest = [response for response in responses if not (isinstance(response, dict) and response.get("no") == GATE_NO)]
    if len(mine) != 1:
        raise InvalidResponses("먼저 묻는 질문의 응답이 빠짐" if not mine else "먼저 묻는 질문의 응답이 두 번 들어옴")
    check_gate_answer(definition, mine[0].get("value"))
    return mine[0]["value"], rest


def _checked_values(definition: dict[str, Any], responses: Any, partial: bool = False) -> tuple[dict[int, int], list[int]]:
    """응답을 하나씩 확인해서 ({문항 번호: 응답 값}, [건너뛴 문항])으로 돌려준다. 문제는 전부 모아 한 번에 알린다.
    partial이면 빠진 문항이 있어도 된다(먼저 묻는 질문에서 마친 실시)."""
    if not isinstance(responses, list):
        raise InvalidResponses("응답은 문항별 목록이어야 합니다.")
    numbers = [item["no"] for item in definition["items"]]

    values: dict[int, int] = {}
    skipped: list[int] = []
    seen: set[int] = set()  # 값이 틀렸더라도 '들어오긴 한' 문항 — 빠진 문항과 구분하려고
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
        if response.get("skipped") is True:  # 학생이 건너뛴 문항 — 값이 같이 있으면 어느 쪽인지 알 수 없어 거부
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
    """정수인가. True/False는 파이썬에서 1/0으로도 통해서 따로 막는다."""
    return isinstance(value, int) and not isinstance(value, bool)


def _units(definition: dict[str, Any]) -> list[list[int]]:
    """채점 단위의 문항 번호 묶음 (F19-a): 묶음 이름(item.group)이 없는 문항은 저마다 [번호] 하나, 같은 이름의 문항들은 한 목록 — 정의에 적힌 순서대로."""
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
    """총점에 점수가 들어간 문항 번호 (F19-b): 묶음 없는 문항은 답했으면 들어가고, 묶음은 답한 진술 가운데 가장 높은 점수의 첫 진술 하나만
    (원판 CATS-2: 'Only count the highest score'). 진술을 하나도 답하지 않은 묶음은 빠진다.
    총점(_unit_scores)과 결과 화면이 같이 쓴다. 화면은 묶음 진술 넷이 모두 3점이면 3, (3), (3), (3)처럼 어느 점수가 총점에 들어갔는지 보여 준다."""
    counted: list[int] = []
    for numbers in _units(definition):
        answered = [no for no in numbers if no in item_scores]
        if answered:
            best = max(item_scores[no] for no in answered)
            counted.append(next(no for no in answered if item_scores[no] == best))
    return counted


def _unit_scores(definition: dict[str, Any], item_scores: dict[int, int]) -> list[int]:
    """답한 단위의 점수: 단위마다 총점에 들어간 문항(counted_items)의 점수. 묶음은 가장 높은 점수 하나."""
    return [item_scores[no] for no in counted_items(definition, item_scores)]


def _total(definition: dict[str, Any], item_scores: dict[int, int]) -> int:
    method = definition["scoring"]["method"]
    if method != "sum":
        raise DefinitionError(f"지원하지 않는 채점 방식: {method}")
    return sum(_unit_scores(definition, item_scores))


def _total_with_missing(definition: dict[str, Any], item_scores: dict[int, int], skipped: list[int]) -> tuple[int | None, bool]:
    """(총점, 환산했는가). 건너뛴 문항이 없으면 그냥 합. 있으면 검사 정의의 무응답 규칙(scoring.missing_rule)을 따른다:
    규칙이 없거나 "none"이면 총점을 내지 않고(산출 불가), "prorate"면 max_missing 문항까지 비례 환산한다."""
    if not skipped:
        return _total(definition, item_scores), False
    rule = definition["scoring"].get("missing_rule") or {"method": "none"}
    if rule["method"] != "prorate" or len(skipped) > rule["max_missing"]:
        return None, False
    return _prorated(definition, item_scores), True


def _prorated(definition: dict[str, Any], item_scores: dict[int, int]) -> int:
    """비례 환산: (답한 단위 합 × 전체 단위 수) ÷ 답한 단위 수를 가장 가까운 정수로 — 0.5는 올림. 묶음이 없으면 단위 = 문항.
    분수(Fraction)로 정확히 계산한다: 소수(float)로는 13.5가 13.4999…가 될 수 있고,
    파이썬 round()는 0.5를 짝수 쪽으로 보낸다(round(4.5) == 4) — 그러면 4/5 같은 구간 경계에서 결과가 갈린다."""
    answered = _unit_scores(definition, item_scores)
    exact = Fraction(sum(answered) * len(_units(definition)), len(answered))
    return math.floor(exact + Fraction(1, 2))


def _category(definition: dict[str, Any], values: dict[int, int]) -> dict[str, Any] | None:
    """위험 구분 (F23-a): 구분을 무거운 것부터 차례로 본다. 조건(any) 가운데 하나라도 맞으면 그 구분이다.
    맞지 않았는데 그 조건이 가리키는 문항 가운데 답하지 않은 것이 있으면 구분하지 않는다(None): 더 무거운 구분이 아니라고 말할 수 없어서다.
    마지막 구분은 조건이 없고 나머지 전부를 받는다. P4 Screener의 표가 이 꼴이다(Higher: 3번이나 4번이 위험 응답, Lower: 1번이나 2번이 위험 응답, Minimal: 둘 다 아님)."""
    for category in definition["scoring"]["categories"]:
        conditions = category.get("any")
        if conditions is None:
            return category
        if any(condition["item_no"] in values and values[condition["item_no"]] in condition["values"] for condition in conditions):
            return category
        if any(condition["item_no"] not in values for condition in conditions):
            return None
    return None


def _interview_sheet_problems(definition: dict[str, Any]) -> list[str]:
    """면담 검사지의 글(interview_sheet, F23-b, F23-e)이 갖춰졌는가. 검사지에만 찍히는 글이다: 제목과, 먼저 묻는 질문 아래의 한 줄.
    먼저 묻는 질문 자체는 정의의 gate에서 읽으므로 gate가 있어야 한다. 문항과 보기는 items에서 읽는다."""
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
    """위험 구분 채점의 정의 확인: 구분은 둘 이상, 이름은 겹치지 않고, 마지막 구분만 조건이 없으며, 조건은 검사에 있는 문항과 그 문항의 보기 값을 가리킨다.
    점수 범위, 구간, 절단점, 역채점, 묶음은 두지 않는다(점수를 더하지 않는 채점이다)."""
    problems: list[str] = []
    scoring = definition.get("scoring", {})
    categories = scoring.get("categories")
    if not isinstance(categories, list) or len(categories) < 2 or not all(isinstance(category, dict) for category in categories):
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
                problems.append(f"위험 구분 '{category.get('label')}'의 조건 값이 {no}번 문항의 보기에 없음: {listed!r}")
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
    """위기 규칙 목록. 지금 정의는 규칙 하나(또는 null)지만, 상담사가 등록하는 검사는 여러 개일 수 있어 목록도 받는다."""
    rule = definition.get("crisis_rule")
    if rule is None:
        return []
    return rule if isinstance(rule, list) else [rule]


def _crisis_items(definition: dict[str, Any], values: dict[int, int]) -> list[int]:
    """위기 규칙에 걸린 문항 번호 — 문항마다 is_crisis_answer로 본다 (문항마다 저장할 때와 같은 판단)."""
    return [no for no in sorted(values) if is_crisis_answer(definition, no, values[no])]
