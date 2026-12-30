"""검사 등록. 학교에서 만든 검사나 사용 허락을 받은 척도를 상담사가 등록한다.

정의 JSON은 기본 제공 검사와 같은 형식이라 채점도 같은 코드(services/scoring.py)로 한다.

- 초안은 비어 있어도 저장되지만, 등록하려면 정의와 사용 허락을 확인해야 한다.
- 한 번이라도 실시한 검사는 문항과 채점을 바꿀 수 없다. 이미 나온 결과를 그 정의로 읽기 때문이다.
- MMPI처럼 출판사가 파는 검사는 등록하지 않고, 결과만 외부 검사 결과로 기록한다.
"""

import secrets
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session

from ..models import Assessment, AssessmentRun
from .scoring import DefinitionError, check_definition

MAX_BYTES = 1_000_000
MAX_ITEMS = 100
MAX_OPTIONS = 10
ID_PREFIX = "reg_"
YES = {"o", "○", "예", "y", "yes", "1", "true", "역채점"}
INFO_KEYS = {
    "검사명": "name",
    "긴 이름": "full_name",
    "측정 영역": "topic",
    "대상": "target",
    "대략 시간(분)": "minutes",
    "안내문": "instruction",
}


class RegistrationError(ValueError):
    """등록할 수 없는 이유. (칸, 문구)의 목록이고 화면에서 칸마다 보여 준다."""

    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__(" / ".join(message for _, message in problems))
        self.problems = problems


class WorkbookError(Exception):
    """엑셀 파일을 읽을 수 없는 이유."""

    def __init__(self, problems: list[str]):
        tail = f" (외 {len(problems) - 5}건)" if len(problems) > 5 else ""
        super().__init__(", ".join(problems[:5]) + tail)
        self.problems = problems


def new_id(db: Session) -> str:
    """등록한 검사의 id. 기본 제공 검사와 겹치지 않도록 'reg_'를 붙인다."""
    while True:
        candidate = ID_PREFIX + secrets.token_hex(4)
        if db.get(Assessment, candidate) is None:
            return candidate


def build_definition(assessment_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """입력값으로 검사 정의를 만든다. 점수 범위는 보기와 문항 수로 계산한다."""
    scale = [{"value": option["value"], "label": option["label"].strip()} for option in body["scale"]]
    items = [
        {
            "no": index,
            "text": item["text"].strip(),
            "crisis_flag": item["crisis_min"] is not None,
            "reverse": bool(item["reverse"]),
        }
        for index, item in enumerate(body["items"], start=1)
    ]
    values = [option["value"] for option in scale]
    lowest = len(items) * min(values) if values and items else 0
    highest = len(items) * max(values) if values and items else 0
    crisis = [
        {"trigger": "item_response", "item_no": index, "min_response": item["crisis_min"], "action": "immediate_alert"}
        for index, item in enumerate(body["items"], start=1)
        if item["crisis_min"] is not None
    ]
    scoring: dict[str, Any] = {
        "method": "sum",
        "min_score": lowest,
        "max_score": highest,
        "bands": [
            {
                "min": band["min"],
                "max": band["max"],
                "label": band["label"].strip(),
                "guidance": band["guidance"].strip(),
            }
            for band in body["bands"]
        ],
        "cutoff": body["cutoff"],
        "cutoff_note": body["cutoff_note"],
    }
    missing = body["missing"]
    if missing["method"] == "prorate":  # 규칙을 적으면 출처가 필요해서, 'none'이면 규칙을 넣지 않는다
        scoring["missing_rule"] = {
            "method": "prorate",
            "max_missing": missing["max_missing"],
            "rounding": "half_up",
            "source": missing["source"].strip(),
        }
    return {
        "id": assessment_id,
        "name": body["name"].strip(),
        "full_name": body["full_name"],
        "topic": body["topic"],
        "target": body["target"],
        "minutes": body["minutes"],
        "instruction": body["instruction"].strip(),
        "version": "1",
        "scale": scale,
        "items": items,
        "scoring": scoring,
        "crisis_rule": crisis or None,
        "license": {"source": body["license"]["source"], "basis": body["license"]["basis"].strip()},
        "print_allowed": False,
        "registered": True,
    }


def _definition_field(message: str) -> str:
    """check_definition의 오류가 어느 칸의 것인지 찾는다."""
    if "구간" in message:
        return "bands"
    if "절단점" in message:
        return "cutoff"
    if "위기" in message:
        return "items"
    if "무응답" in message:
        return "missing_source"
    return "definition"


def check_registration(definition: dict[str, Any], license_confirmed: bool) -> None:
    """등록할 수 있는지 확인한다. 문제가 있으면 칸마다 모아 RegistrationError로 알린다."""
    problems: list[tuple[str, str]] = []
    if not definition["name"]:
        problems.append(("name", "검사명을 적어 주세요."))
    if not definition["instruction"]:
        problems.append(("instruction", "안내문을 적어 주세요."))
    if len(definition["scale"]) < 2:
        problems.append(("scale", "보기는 둘 이상이어야 합니다."))
    if any(not option["label"] for option in definition["scale"]):
        problems.append(("scale", "보기 이름이 비어 있습니다."))
    if not definition["items"]:
        problems.append(("items", "문항이 하나는 있어야 합니다."))
    if any(not item["text"] for item in definition["items"]):
        problems.append(("items", "비어 있는 문항이 있습니다."))
    if not definition["scoring"]["bands"]:
        problems.append(("bands", "점수 구간을 하나는 정해 주세요."))
    if any(not band["label"] for band in definition["scoring"]["bands"]):
        problems.append(("bands", "구간 이름이 비어 있습니다."))
    rule = definition["scoring"].get("missing_rule")
    if rule is not None and not rule["source"]:
        problems.append(("missing_source", "무응답 규칙의 근거를 적어 주세요."))
    license = definition.get("license", {})
    if license.get("source") is None:
        problems.append(("source", "출처 종류를 골라 주세요."))
    elif license["source"] != "own" and not license.get("basis"):
        problems.append(("basis", "출처 또는 허락 근거를 적어 주세요."))
    if not license_confirmed:
        problems.append(("confirmed", "사용권 확인에 표시해 주세요."))
    if not problems:
        try:
            check_definition(definition)
        except DefinitionError as error:
            message = str(error)
            if message.startswith(definition["id"] + ": "):
                message = message.split(": ", 1)[1]
            for part in message.split(" / "):  # check_definition은 여러 문제를 ' / '로 이어서 준다
                problems.append((_definition_field(part), part))
    if problems:
        raise RegistrationError(problems)


def structure(definition: dict[str, Any]) -> tuple:
    """실시한 뒤에는 바꿀 수 없는 부분(보기, 문항, 채점)."""
    return (
        [(option["value"], option["label"]) for option in definition["scale"]],
        [(item["text"], bool(item.get("reverse")), bool(item.get("crisis_flag"))) for item in definition["items"]],
        definition["scoring"],
        definition.get("crisis_rule"),
    )


def run_count(db: Session, assessment_id: str) -> int:
    return db.query(AssessmentRun).filter(AssessmentRun.assessment_id == assessment_id).count()


def registry_out(assessment: Assessment, owner_name: str | None, runs: int, mine: bool) -> dict[str, Any]:
    """등록 화면에 보낼 값."""
    definition = assessment.definition
    scoring = definition.get("scoring", {})
    crisis = (
        {rule["item_no"]: rule["min_response"] for rule in (definition.get("crisis_rule") or [])}
        if isinstance(definition.get("crisis_rule"), list)
        else {}
    )
    rule = scoring.get("missing_rule")
    return {
        "id": assessment.id,
        "name": definition.get("name", assessment.name),
        "full_name": definition.get("full_name"),
        "topic": definition.get("topic"),
        "target": definition.get("target"),
        "minutes": definition.get("minutes"),
        "instruction": definition.get("instruction", ""),
        "scale": [{"value": option["value"], "label": option["label"]} for option in definition.get("scale", [])],
        "items": [
            {
                "no": item["no"],
                "text": item["text"],
                "reverse": bool(item.get("reverse")),
                "crisis_min": crisis.get(item["no"]),
            }
            for item in definition.get("items", [])
        ],
        "bands": [
            {"min": band["min"], "max": band["max"], "label": band["label"], "guidance": band.get("guidance", "")}
            for band in scoring.get("bands", [])
        ],
        "cutoff": scoring.get("cutoff"),
        "cutoff_note": scoring.get("cutoff_note"),
        "missing": {"method": "prorate", "max_missing": rule["max_missing"], "source": rule.get("source", "")}
        if rule
        else {"method": "none", "max_missing": None, "source": ""},
        "license": {
            "source": definition.get("license", {}).get("source"),
            "basis": definition.get("license", {}).get("basis", ""),
            "confirmed": assessment.license_confirmed,
        },
        "visibility": assessment.visibility,
        "status": assessment.status,
        "version": assessment.version,
        "owner_name": owner_name,
        "mine": mine,
        "run_count": runs,
        "locked": runs > 0,
        "created_at": assessment.created_at,
    }


def template_workbook() -> bytes:
    book = Workbook()
    info = book.active
    info.title = "검사"
    for key in INFO_KEYS:
        info.append([key, None])
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 60
    options = book.create_sheet("보기")
    options.append(["값", "이름"])
    for value in range(4):
        options.append([value, None])
    options.column_dimensions["B"].width = 24
    items = book.create_sheet("문항")
    items.append(["번호", "문항", "역채점(O)", "위기 문항 기준값"])
    for no in range(1, 11):
        items.append([no, None, None, None])
    items.column_dimensions["B"].width = 70
    items.column_dimensions["C"].width = 12
    items.column_dimensions["D"].width = 16
    for sheet in (info, options, items):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    text = _text(value)
    return int(text) if text.lstrip("-").isdigit() else None


def parse_workbook(data: bytes, filename: str = "") -> dict[str, Any]:
    """엑셀 양식에서 입력값을 읽는다."""
    if len(data) > MAX_BYTES:
        raise WorkbookError(["파일이 너무 큽니다 (1MB까지)."])
    if data[:2] != b"PK":
        raise WorkbookError(["엑셀 파일(.xlsx)만 업로드할 수 있습니다. 양식을 다운로드해 채워 주세요."])
    try:
        book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception:  # openpyxl은 파일이 깨졌을 때 여러 종류의 예외를 낸다
        raise WorkbookError(["엑셀 파일을 읽을 수 없습니다. 양식을 다운로드해 채워 주세요."]) from None
    sheets = {name.strip(): book[name] for name in book.sheetnames}
    problems: list[str] = []
    out: dict[str, Any] = {
        "name": None,
        "full_name": None,
        "topic": None,
        "target": None,
        "minutes": None,
        "instruction": None,
        "scale": [],
        "items": [],
        "notes": [],
    }

    info = sheets.get("검사")
    if info is not None:
        for row in info.iter_rows(values_only=True):
            key, value = (_text(row[0]) if row else ""), (row[1] if len(row) > 1 else None)
            field = INFO_KEYS.get(key)
            if field is None or _text(value) == "":
                continue
            if field == "minutes":
                minutes = _int(value)
                if minutes is None or not 1 <= minutes <= 180:
                    problems.append("검사 시트: 대략 시간(분)은 1~180 사이의 숫자여야 합니다.")
                else:
                    out["minutes"] = minutes
            else:
                out[field] = _text(value)[:300]

    options = sheets.get("보기")
    if options is not None:
        seen: set[int] = set()
        for line, row in enumerate(options.iter_rows(values_only=True), start=1):
            if line == 1 and _text(row[0]) == "값":
                continue
            if not row or all(_text(cell) == "" for cell in row[:2]):
                continue
            value = _int(row[0])
            label = _text(row[1]) if len(row) > 1 else ""
            if value is None:
                problems.append(f"보기 시트 {line}줄: 값은 정수여야 합니다.")
            elif value in seen:
                problems.append(f"보기 시트 {line}줄: 값 {value}이 두 번 있습니다.")
            else:
                seen.add(value)
                out["scale"].append({"value": value, "label": label[:40]})
        if len(out["scale"]) > MAX_OPTIONS:
            problems.append(f"보기는 {MAX_OPTIONS}개까지입니다.")

    items = sheets.get("문항")
    if items is None:
        problems.append("'문항' 시트가 없습니다. 양식을 다운로드해 채워 주세요.")
    else:
        values = {option["value"] for option in out["scale"]}
        for line, row in enumerate(items.iter_rows(values_only=True), start=1):
            if line == 1 and _text(row[0]).startswith("번호"):
                continue
            text = _text(row[1]) if len(row) > 1 else ""
            if text == "":
                continue  # 번호만 있고 문항이 빈 줄
            reverse = _text(row[2]).lower() in YES if len(row) > 2 else False
            crisis_min = None
            if len(row) > 3 and _text(row[3]) != "":
                crisis_min = _int(row[3])
                if crisis_min is None:
                    problems.append(f"문항 시트 {line}줄: 위기 문항 기준값은 보기의 값(정수)이어야 합니다.")
                elif values and crisis_min not in values:
                    problems.append(f"문항 시트 {line}줄: 위기 문항 기준값 {crisis_min}이 보기에 없습니다.")
            out["items"].append({"text": text[:300], "reverse": reverse, "crisis_min": crisis_min})
        if not out["items"]:
            problems.append("문항 시트에 문항이 없습니다.")
        if len(out["items"]) > MAX_ITEMS:
            problems.append(f"문항은 {MAX_ITEMS}개까지입니다.")
    book.close()
    if problems:
        raise WorkbookError(problems)
    reversed_count = sum(1 for item in out["items"] if item["reverse"])
    crisis_count = sum(1 for item in out["items"] if item["crisis_min"] is not None)
    out["notes"] = [
        f"문항 {len(out['items'])}개"
        + (f", 보기 {len(out['scale'])}개" if out["scale"] else "")
        + (f", 역채점 {reversed_count}문항" if reversed_count else "")
        + (f", 위기 문항 {crisis_count}" if crisis_count else "")
    ]
    return out
