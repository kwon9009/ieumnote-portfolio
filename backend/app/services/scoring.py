"""검사 채점 엔진 — 검사 정의(data/assessments/*.json) + 학생 응답 → 총점 · 구간 · 위기 여부.

순수 함수로 만든다: DB · 현재 시각 · 네트워크를 건드리지 않고, 받은 것만으로 계산한다.
  - 같은 입력이면 언제나 같은 결과 → 테스트가 쉽다
  - 종이 입력(A) · 화면 실시(B) · 문답형(P3)이 모두 이 함수를 쓴다 → 실시 방식에 따라 점수가 달라질 수 없다
  - AI가 끼어들어도 점수와 위기 판단은 이 코드가 정한다 → "AI는 전달자"가 코드로 보장된다 (DEV_FLOW 2-2)
"""
from dataclasses import dataclass
from typing import Any


class InvalidResponses(ValueError):
    """응답이 검사 정의와 맞지 않는다 → 채점을 거부한다.
    틀린 점수가 조용히 저장되는 것이 이 제품에서 가장 나쁜 실패라서, 애매하면 계산하지 않는다."""


class DefinitionError(ValueError):
    """검사 정의(JSON) 자체가 잘못됐다 — 학생 응답이 아니라 우리 쪽 실수."""


@dataclass(frozen=True)
class ScoreResult:
    total: int | None  # 총점. 건너뛴 문항이 있으면 None (산출 불가)
    band_label: str | None  # 구간 이름 (예: "중간 수준"). 총점이 없으면 None
    band_guidance: str | None  # 구간 안내 (상담사용, 예: "상담 개입 검토"). 총점이 없으면 None
    crisis: bool  # 위기 규칙이 하나라도 걸렸는가 — 총점과 상관없다 (답한 문항으로 본다)
    crisis_items: list[int]  # 위기 규칙에 걸린 문항 번호 (예: [9])
    item_scores: dict[int, int]  # 문항 번호 → 점수 (답한 문항만, 결과 화면의 문항별 점수)
    skipped_items: list[int]  # 학생이 건너뛴 문항 번호 — 답하지 않은 것도 정보다 (2-4 ②-b)


def score(definition: dict[str, Any], responses: list[dict[str, Any]]) -> ScoreResult:
    """응답을 채점한다. 응답은 [{"no": 1, "value": 2}, {"no": 9, "skipped": true}, ...] 모양 (다른 칸, 예: "note"는 무시한다).
    모든 문항이 '답함' 또는 '건너뜀'이어야 한다 — 아예 빠진 문항(아직 안 본 문항)이 있으면 거부한다."""
    values, skipped = _checked_values(definition, responses)  # {문항 번호: 응답 값}, [건너뛴 문항]
    # 문항별 점수: 지금 두 검사는 응답 값 그대로. 역채점 · 하위척도가 있는 검사를 받게 되면 여기서 바꾼다
    item_scores = {no: values[no] for no in sorted(values)}
    crisis_items = _crisis_items(definition, values)  # 답한 문항으로 판단 — 건너뛴 위기 문항은 저장 단계에서 따로 알린다
    if skipped:
        # 무응답이 있으면 총점 · 구간을 내지 않는다 ('애매하면 계산하지 않는다').
        # 검사별 무응답 규칙(예: APA판 PHQ-9 — 1~2문항이면 비례 환산)은 지침을 확인한 뒤 정의 파일에 출처와 함께 넣는다
        total, band = None, None
    else:
        total = _total(definition, item_scores)
        band = _band(definition, total)
    return ScoreResult(
        total=total,
        band_label=band["label"] if band else None,
        band_guidance=band.get("guidance", "") if band else None,
        crisis=bool(crisis_items),
        crisis_items=crisis_items,
        item_scores=item_scores,
        skipped_items=skipped,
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

    scoring = definition.get("scoring", {})
    if scoring.get("method") != "sum":
        problems.append(f"지원하지 않는 채점 방식: {scoring.get('method')}")
    elif options and numbers:
        lowest, highest = len(numbers) * min(options), len(numbers) * max(options)
        if (scoring.get("min_score"), scoring.get("max_score")) != (lowest, highest):
            problems.append(f"점수 범위가 문항 · 보기와 안 맞음: 정의 {scoring.get('min_score')}~{scoring.get('max_score')}, 계산 {lowest}~{highest}")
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

    flagged = {item.get("no") for item in definition.get("items", []) if item.get("crisis_flag")}
    ruled = set()
    for rule in _crisis_rules(definition):
        if rule.get("trigger") != "item_response":
            problems.append(f"모르는 위기 규칙: {rule.get('trigger')}")
            continue
        ruled.add(rule.get("item_no"))
        if rule.get("item_no") not in numbers:
            problems.append(f"위기 규칙의 문항이 검사에 없음: {rule.get('item_no')}")
        if rule.get("min_response") not in options:
            problems.append(f"위기 규칙의 기준 값이 보기에 없음: {rule.get('min_response')}")
    if flagged != ruled:
        problems.append(f"문항의 crisis_flag {sorted(flagged)}와 위기 규칙의 문항 {sorted(ruled)}이 다름")

    if problems:
        raise DefinitionError(f"{definition.get('id')}: " + " / ".join(problems))


def check_item(definition: dict[str, Any], no: Any) -> None:
    """검사에 있는 문항 번호인가 (건너뛰기를 저장할 때도). 아니면 InvalidResponses — score()와 같은 문구."""
    if not _is_int(no) or no not in [item["no"] for item in definition["items"]]:
        raise InvalidResponses(f"검사에 없는 문항: {no!r}")


def check_answer(definition: dict[str, Any], no: Any, value: Any) -> None:
    """응답 하나를 확인한다 (문항마다 저장할 때, 2-4 ②). 틀리면 InvalidResponses — score()와 같은 문구."""
    check_item(definition, no)
    if not _is_int(value) or value not in {option["value"] for option in definition["scale"]}:
        raise InvalidResponses(f"{no}번 문항의 응답이 보기에 없음: {value!r}")


def is_crisis_item(definition: dict[str, Any], no: int) -> bool:
    """위기 규칙이 걸린 문항인가 (예: PHQ-A 9번). 이 문항을 건너뛰면 상담사에게 '확인 권장'을 알린다 (2-4 ②-b)."""
    return any(rule.get("item_no") == no for rule in _crisis_rules(definition))


def is_crisis_answer(definition: dict[str, Any], no: int, value: int) -> bool:
    """응답 하나가 위기 규칙에 걸리는가. 총점과 상관없이 그 문항 하나만 본다 (예: PHQ-A 9번이 1 이상이면 위기).
    채점(score)과 문항마다 저장(2-4 ②)이 이 함수 하나를 같이 쓴다 — 위기 판단이 두 군데로 갈라지지 않게."""
    for rule in _crisis_rules(definition):
        if rule.get("trigger") != "item_response":
            raise DefinitionError(f"모르는 위기 규칙: {rule.get('trigger')}")
        if rule["item_no"] == no and value >= rule["min_response"]:
            return True
    return False


def _checked_values(definition: dict[str, Any], responses: Any) -> tuple[dict[int, int], list[int]]:
    """응답을 하나씩 확인해서 ({문항 번호: 응답 값}, [건너뛴 문항])으로 돌려준다. 문제는 전부 모아 한 번에 알린다."""
    if not isinstance(responses, list):
        raise InvalidResponses("응답은 문항별 목록이어야 합니다.")
    numbers = [item["no"] for item in definition["items"]]
    options = {option["value"] for option in definition["scale"]}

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
        if not _is_int(value) or value not in options:
            problems.append(f"{no}번 문항의 응답이 보기에 없음: {value!r}")
            continue
        values[no] = value

    missing = [no for no in numbers if no not in seen]
    if missing:
        problems.append("응답이 빠진 문항: " + ", ".join(f"{no}번" for no in missing))
    if problems:
        raise InvalidResponses(" / ".join(problems))
    return values, sorted(skipped)


def _is_int(value: Any) -> bool:
    """정수인가. True/False는 파이썬에서 1/0으로도 통해서 따로 막는다."""
    return isinstance(value, int) and not isinstance(value, bool)


def _total(definition: dict[str, Any], item_scores: dict[int, int]) -> int:
    method = definition["scoring"]["method"]
    if method != "sum":
        raise DefinitionError(f"지원하지 않는 채점 방식: {method}")
    return sum(item_scores.values())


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
