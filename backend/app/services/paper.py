"""종이 검사지 (F8, 결정 29 · 70): 인쇄 배치표와 사진 읽기.

인쇄와 읽기가 같은 배치표(sheet_layout)를 쓴다 — 화면은 이 표대로 검사지를 그리고(SheetPrintPage), 사진은 이 표대로 읽는다.
단위는 mm (A4 = 210 × 297). 네 귀퉁이의 ArUco 표식(4×4 격자, id로 어느 검사의 검사지인지 안다)으로 사진을 평면으로 편 뒤,
동그라미 안이 얼마나 어두운지로 고른 보기를 읽는다. 사진은 저장하지 않는다 — 읽은 답을 화면에 미리 채울 뿐이고, 저장은 상담사가 확인한 뒤 평소처럼(PUT answers).
검사지엔 학생 자리가 없다(결정 29 — 한 장을 복사해 반 전체에 써도 되게). 어느 학생의 것인지는 올릴 때 그 실시(run)가 말한다.
"""
import base64
from dataclasses import dataclass

import cv2
import numpy as np

from .scoring import is_risk_answer, options_of

TEMPLATE_VERSION = 3  # 배치표가 바뀌면 올린다 — 검사지 바닥에 찍힌다. 배치가 바뀌면 표식 id도 새로 받아야 옛 검사지를 새 표로 읽지 않는다.
# v2(F18-d): 지시문이 길면 첫 문항 줄이 내려간다(first_row_top).
# v3(F18-e): 보기 이름 줄의 높이(header_height)와 문항 줄의 높이(row_height)를 글 길이로 계산한다 — GAD-7의 '2주 중 절반 이상 방해 받았다'가 세 줄로 접혀 첫 문항과 겹쳤고,
#   PC-PTSD-5처럼 두 줄 문항이 섞이면 줄 간격이 제각각으로 보였다. 문항 글 칸은 보기 열 앞까지 넓힌다(보기가 둘이면 더 넓다). 네 검사의 표식 id를 20번부터 새로 받았다(4~19는 은퇴).

PAGE_W, PAGE_H = 210.0, 297.0  # A4 세로
MARKER = 12.0  # 표식 한 변
MARKER_MARGIN = 12.0  # 종이 끝에서 표식까지 — 프린터가 못 찍는 가장자리(보통 4~5mm) 밖
MAX_ITEMS = 18  # 한 장에 들어가는 문항 수 — 더 길면 인쇄용 검사지를 만들지 않는다
TEXT_X, TEXT_GAP = 14.0, 3.0  # 문항 글 칸의 왼쪽, 글 칸 끝 ~ 첫 보기 이름 칸 사이
ROW_TOP, ROW_H = 66.0, 11.0  # 첫 문항 줄 위쪽(지시문 · 보기 이름이 짧을 때), 줄 높이(문항이 한두 줄일 때 — 두 줄이면 글 10mm가 꽉 차서 ROW_PAD만큼 더 준다)
ITEM_UNIT = 4.0  # 문항 글자 한 자의 너비 추정(10.5pt 한글 약 3.7mm) — 실제보다 넓게 잡아 줄 수를 적게 세지 않는다. 영문 · 숫자 · 띄어쓰기는 0.55자
ITEM_LINE = 5.0  # 문항 한 줄 높이(10.5pt × 1.35)
ROW_PAD = 4.0  # 문항 글 위아래 여백 합 — 줄 높이 = max(ROW_H, 줄 수 × ITEM_LINE + ROW_PAD)
OPTION_LABEL_W = 17.0  # 보기 이름 칸 너비 — index.css .sheet-option의 width와 같다(보기 사이 간격과 같아 이웃과 닿는다)
OPTION_UNIT = 3.2  # 보기 이름 글자 한 자의 너비 추정(8.5pt 한글 약 3.0mm) — 넓게 잡는다. 보기 이름이 접히는 줄 수를 적게 세면 첫 문항과 겹친다
OPTION_VALUE_H, OPTION_LINE = 4.4, 3.75  # 보기 값 줄(10pt × 1.25), 보기 이름 한 줄(8.5pt × 1.25)
HEADER_GAP, HEADER_PAD = 2.0, 1.5  # 지시문 끝 ~ 보기 이름 칸 위, 보기 이름 끝 ~ 첫 문항 줄 위
INSTRUCTION_TOP = 41.0  # 지시문 위쪽 — index.css .sheet-instruction의 top과 같다
INSTRUCTION_LINE = 5.6  # 지시문 한 줄 높이(11pt × 1.45)
INSTRUCTION_W = 182.0  # 지시문 칸 너비 — index.css .sheet-instruction의 width와 같다
INSTRUCTION_UNIT = 4.5  # 지시문 글자 한 자의 너비 추정(11pt 한글 약 3.9mm) — 넓게 잡아 줄 수를 적게 세지 않는다(줄 끝에서 낱말이 통째로 넘어가는 몫까지). 영문 · 숫자 · 띄어쓰기는 0.55자(F18-e, 전엔 한 줄 40자로 세어 PC-PTSD-5가 두 줄이나 비었다)
ROWS_BOTTOM = 268.0  # 문항 줄이 닿을 수 있는 가장 아래 — 아래쪽 표식(273mm부터) 위
MARK_HINT = "해당하는 동그라미를 칠하거나 ✓ 표시하세요."  # 지시문 끝에 붙는 한 문장 — 줄 수 추정에 넣으려고 서버가 붙인다(화면은 그대로 그린다)
OPTION_RIGHT_X, OPTION_GAP = 191.0, 17.0  # 마지막 보기 동그라미의 가운데, 보기 사이
BUBBLE_R = 2.3  # 동그라미 반지름 — 지름 4.6mm, OMR 칸 크기. 펜으로 한두 번에 칠해지고 ✓도 들어간다 (사용자 리뷰: 6.4mm는 칠하기엔 너무 컸다)
PX_PER_MM = 5  # 읽을 때 종이 한 mm를 몇 픽셀로 펴는가 (1050 × 1485) — 동그라미가 작아진 만큼 조금 더 촘촘히
MAX_SIDE = 2400  # 사진이 이보다 크면 줄여서 읽는다 — 휴대폰 사진(4000px)도 1초 안에
SAMPLE_R = 0.85  # 동그라미 안쪽 어디까지 볼까 (반지름의 비율) — 인쇄된 테두리 바로 안까지. ✓ 표시처럼 작은 표시도 잡게
INK_DELTA = 60  # 종이색보다 이만큼 어두우면 '칠한 것' (연필도 잡힌다)
MARK_MIN = 0.12  # 줄에서 가장 옅은 동그라미보다 이만큼 더 차 있어야 '표시했다' (✓ 하나가 대략 0.15~0.2, 칠하면 0.8 넘게)
SECOND_RATIO = 0.5  # 둘째로 짙은 동그라미가 첫째의 이 비율을 넘으면 '둘 이상 표시' — 상담사가 본다

DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)  # id 0~49. 검사마다 4개(정의 파일의 print_marker_id부터)
RETIRED_MARKER_IDS = range(4, 20)  # v2까지의 네 검사(GAD-7 4~7 · PHQ-A 8~11 · PHQ-9 12~15 · PC-PTSD-5 16~19) — v3에서 20번부터 새로 받았다. 이 id가 보이면 옛 검사지


class SheetError(ValueError):
    """사진을 읽지 못한 이유 — 상담사에게 그대로 보여 준다."""


def is_printable(definition: dict) -> bool:
    """인쇄용 검사지를 만들 수 있는 검사인가: 정의 파일이 허용했고(print_allowed, 결정 29 ② — 한국어판 · 사용 조건을 확인한 검사만), 표식 id가 있고, 한 장에 들어간다."""
    items = definition.get("items", [])
    return (definition.get("print_allowed") is True and isinstance(definition.get("print_marker_id"), int)
            and not any(item.get("options") for item in items)  # 문항마다 보기가 다른 검사(F23-a)는 이 검사지로 그리지 못한다(보기 열이 하나다)
            and len(items) <= MAX_ITEMS and first_row_top(definition) + row_height(definition) * len(items) <= ROWS_BOTTOM)  # 지시문 · 보기 이름이 길거나 문항이 길면 그만큼 덜 들어간다


def has_interview_sheet(definition: dict) -> bool:
    """면담 기록지를 뽑을 수 있는 검사인가 (F23-b): 정의에 기록지의 글(interview_sheet)이 있다. 지금은 P4 Screener 하나다."""
    return isinstance(definition.get("interview_sheet"), dict)


def interview_sheet(definition: dict) -> dict:
    """면담 기록지에 찍을 것 (F23-b): 정의의 글에 문항과 보기를 붙인다. 화면이 이대로 그려 인쇄한다(InterviewSheet).
    보기마다 위험 응답인지(원판 양식의 음영 칸, 채점의 위험 구분 조건에서 읽는다)와 그 보기를 골랐을 때 덧붙여 적는 말의 물음을 싣는다.
    문항과 보기는 면담 입력 화면과 같은 곳(options_of)에서 읽으므로 종이에 적은 것을 그대로 옮겨 입력할 수 있다.
    사진으로 읽는 검사지(sheet_layout)와 다르다: 학생에게 나눠 주지 않고 상담사가 묻고 적는다. 그래서 표식도 자리 숫자도 없다."""
    if not has_interview_sheet(definition):
        raise SheetError("면담 기록지가 없는 검사입니다.")
    sheet = definition["interview_sheet"]
    items = []
    for item in definition["items"]:
        followup = item.get("followup") or {}
        items.append({
            "no": item["no"],
            "text": item["text"],
            "options": [
                {"label": option["label"], "risk": is_risk_answer(definition, item["no"], option["value"]),
                 "followup": followup.get("label") if option["value"] in (followup.get("values") or []) else None}
                for option in options_of(definition, item["no"])
            ],
        })
    return {
        "assessment_id": definition["id"],
        "title": sheet["title"],
        "gate": sheet["gate"],
        "gate_options": [option["label"] for option in definition["scale"]],
        "gate_note": sheet["gate_note"],
        "questions_title": sheet["questions_title"],
        "items": items,
        "table": sheet["table"],
        "shade_note": sheet["shade_note"],
        "source": definition.get("print_source") or "",
    }


def sheet_instruction(definition: dict) -> str:
    """검사지에 찍는 지시문 = 정의의 지시문 + 표시 방법 한 문장. 정의의 줄바꿈은 단락으로 남는다(PC-PTSD-5의 외상 경험 질문)."""
    return f"{(definition.get('instruction') or '').strip()} {MARK_HINT}".strip()


def _instruction_lines(text: str) -> int:
    return _wrapped_lines(text, INSTRUCTION_W, INSTRUCTION_UNIT)


def _tenth_up(value: float) -> float:
    """0.1mm 단위로 올림 — 사이 간격이 반올림으로 줄어들지 않게"""
    return -(-round(value * 100) // 10) / 10


def _units(text: str) -> float:
    """글의 너비를 한글 글자 수로: 한글 · 한자 한 자 = 1, 영문 · 숫자 · 띄어쓰기 · 문장부호 = 0.55."""
    return sum(1.0 if ord(char) >= 0x1100 else 0.55 for char in text)


def _wrapped_lines(text: str, width: float, unit: float) -> int:
    """너비 width(mm)의 칸에 글이 몇 줄로 접히는가 — 넉넉히(unit을 실제보다 크게 주어) 센다. 줄바꿈은 단락마다 더한다."""
    return sum(max(1, -(-int(_units(paragraph) * unit * 100) // int(width * 100))) for paragraph in text.split("\n"))


def _instruction_bottom(definition: dict) -> float:
    return INSTRUCTION_TOP + _instruction_lines(sheet_instruction(definition)) * INSTRUCTION_LINE


def header_height(definition: dict) -> float:
    """보기 이름 줄(값 + 이름)의 높이(mm): 가장 길게 접히는 보기 이름을 따른다 — GAD-7의 '2주 중 절반 이상 방해 받았다'는 17mm 칸에서 세 줄(F18-e)."""
    lines = max(_wrapped_lines(option["label"], OPTION_LABEL_W - 1.0, OPTION_UNIT) for option in definition["scale"])
    return round(OPTION_VALUE_H + lines * OPTION_LINE + HEADER_PAD, 2)


def first_row_top(definition: dict) -> float:
    """첫 문항 줄의 위쪽(mm): 지시문 아래에 보기 이름 줄이 다 들어간 뒤 — 지시문 · 보기 이름이 짧으면 ROW_TOP(66), 길면 그만큼 내려간다(F18-d · e)."""
    return max(ROW_TOP, _tenth_up(_instruction_bottom(definition) + HEADER_GAP + header_height(definition)))


def header_top(definition: dict) -> float:
    """보기 이름 줄의 위쪽(mm) — 첫 문항 줄 바로 위에 붙인다. 지시문과는 HEADER_GAP 이상 떨어진다."""
    return round(first_row_top(definition) - header_height(definition), 2)


def text_width(definition: dict) -> float:
    """문항 글 칸의 너비(mm): 첫 보기 이름 칸 앞까지 — 보기가 둘(PC-PTSD-5)이면 넷일 때보다 넓다."""
    first_x = _option_x(len(definition["scale"]))[0]
    return round(first_x - OPTION_LABEL_W / 2 - TEXT_GAP - TEXT_X, 1)


def row_height(definition: dict) -> float:
    """문항 줄의 높이(mm) — 한 검사지 안에서는 모두 같다(줄 간격이 고르게). 가장 길게 접히는 문항이 들어가는 높이."""
    width = text_width(definition) - 2.0  # index.css .sheet-item의 padding-right
    lines = max(_wrapped_lines(f"{item['no']}. {item['text']}", width, ITEM_UNIT) for item in definition["items"]) if definition.get("items") else 1
    return max(ROW_H, round(lines * ITEM_LINE + ROW_PAD, 1))


def marker_ids(definition: dict) -> list[int]:
    """네 귀퉁이 표식의 id — 왼쪽 위, 오른쪽 위, 왼쪽 아래, 오른쪽 아래 순."""
    base = definition["print_marker_id"]
    return [base, base + 1, base + 2, base + 3]


def marker_bits(marker_id: int) -> list[list[int]]:
    """표식 하나를 6×6 격자(1 = 검정)로 — 화면이 그대로 그려 인쇄한다. 바깥 한 줄은 늘 검정 테두리, 안의 4×4가 id."""
    image = cv2.aruco.generateImageMarker(DICTIONARY, marker_id, 6, borderBits=1)  # 6픽셀 = 격자 한 칸에 1픽셀
    return [[int(value == 0) for value in row] for row in image.tolist()]


def _marker_centers() -> list[tuple[float, float]]:
    half = MARKER / 2
    near, far_x, far_y = MARKER_MARGIN + half, PAGE_W - MARKER_MARGIN - half, PAGE_H - MARKER_MARGIN - half
    return [(near, near), (far_x, near), (near, far_y), (far_x, far_y)]


def _option_x(count: int) -> list[float]:
    return [OPTION_RIGHT_X - (count - 1 - index) * OPTION_GAP for index in range(count)]


def sheet_layout(definition: dict) -> dict:
    """인쇄 배치표. 화면(SheetPrintPage)은 이 숫자(mm)대로 그리고, read_sheet는 이 숫자대로 읽는다 — 둘이 어긋날 수 없다."""
    if not is_printable(definition):
        raise SheetError("인쇄용 검사지가 없는 검사입니다.")
    options = definition["scale"]
    xs = _option_x(len(options))
    top, row_h = first_row_top(definition), row_height(definition)
    return {
        "assessment_id": definition["id"],
        "name": definition["name"],
        "title": f"{definition['name']} {definition.get('topic') or ''}".strip() + " 검사지",
        "instruction": sheet_instruction(definition),
        "footer": f"{definition.get('print_source') or ''} 이음노트 검사지 v{TEMPLATE_VERSION}".strip(),
        "page_width": PAGE_W,
        "page_height": PAGE_H,
        "markers": [
            {"id": marker_id, "x": cx - MARKER / 2, "y": cy - MARKER / 2, "size": MARKER, "bits": marker_bits(marker_id)}
            for marker_id, (cx, cy) in zip(marker_ids(definition), _marker_centers())
        ],
        "options": [{"value": option["value"], "label": option["label"], "x": x} for option, x in zip(options, xs)],
        "bubble_radius": BUBBLE_R,
        "text_x": TEXT_X,
        "text_width": text_width(definition),
        "header_top": header_top(definition),
        "header_height": header_height(definition),
        "row_height": row_h,
        "row_top": top,
        "items": [{"no": item["no"], "text": item["text"], "y": round(top + row_h * index + row_h / 2, 2)} for index, item in enumerate(definition["items"])],
        "template_version": TEMPLATE_VERSION,
    }


@dataclass
class Reading:
    """사진 한 장을 읽은 결과."""
    assessment_id: str
    answers: list[dict]  # [{"no", "value", "status": read | blank | unclear, "fills": [...]}]
    image: str  # 평면으로 편 검사지 (JPEG, base64) — 화면이 읽은 답 옆에 나란히 보여 준다
    width: int
    height: int
    marks: list[dict]  # 동그라미 자리(픽셀) — 화면이 사진 위에 읽은 표시를 그린다


def _decode(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SheetError("사진 파일을 읽을 수 없습니다. JPG나 PNG로 올려 주세요.")
    height, width = image.shape
    longest = max(height, width)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        image = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    return image


def _find_markers(gray: np.ndarray) -> dict[int, tuple[float, float]]:
    """표식 id → 사진 위 가운데 점."""
    detector = cv2.aruco.ArucoDetector(DICTIONARY, cv2.aruco.DetectorParameters())
    corners, ids, _rejected = detector.detectMarkers(gray)
    found: dict[int, tuple[float, float]] = {}
    if ids is not None:
        for marker_id, quad in zip(ids.ravel().tolist(), corners):
            center = quad[0].mean(axis=0)
            found[marker_id] = (float(center[0]), float(center[1]))
    return found


def _fill_of(warped: np.ndarray, cx: float, cy: float, paper: float) -> float:
    """동그라미 안쪽에서 '칠해진' 픽셀의 비율 (0~1)."""
    radius = BUBBLE_R * SAMPLE_R * PX_PER_MM
    x, y = round(cx * PX_PER_MM), round(cy * PX_PER_MM)
    size = round(radius)
    patch = warped[max(y - size, 0):y + size + 1, max(x - size, 0):x + size + 1]
    ys, xs = np.ogrid[-size:size + 1, -size:size + 1]
    mask = (xs * xs + ys * ys) <= radius * radius
    mask = mask[:patch.shape[0], :patch.shape[1]]
    inside = patch[mask]
    if inside.size == 0:
        return 0.0
    return float((inside < paper - INK_DELTA).mean())


def read_sheet(data: bytes, definitions: list[dict]) -> Reading:
    """사진 한 장을 읽는다. definitions: 인쇄할 수 있는 검사 정의들 — 표식 id로 어느 검사지인지 알아본다. 못 읽으면 SheetError(이유)."""
    gray = _decode(data)
    found = _find_markers(gray)
    definition = next((one for one in definitions if is_printable(one) and set(marker_ids(one)) <= found.keys()), None)
    if definition is None:
        if not found:
            raise SheetError("검사지의 네 귀퉁이 표식을 찾지 못했습니다. 종이 전체가 들어가게, 그늘 없이 찍어 주세요.")
        if len(found) >= 4 and all(marker_id in RETIRED_MARKER_IDS for marker_id in found):
            raise SheetError("지난 판(v2까지)으로 인쇄한 검사지입니다. 문항 자리가 달라 읽을 수 없으니 새로 인쇄한 검사지로 실시해 주세요.")
        raise SheetError(f"네 귀퉁이 표식이 다 보이게 찍어 주세요. (찾은 표식 {len(found)}개)")

    source = np.float32([found[marker_id] for marker_id in marker_ids(definition)])
    target = np.float32([(x * PX_PER_MM, y * PX_PER_MM) for x, y in _marker_centers()])
    matrix = cv2.getPerspectiveTransform(source, target)
    width, height = round(PAGE_W * PX_PER_MM), round(PAGE_H * PX_PER_MM)
    warped = cv2.warpPerspective(gray, matrix, (width, height), flags=cv2.INTER_AREA, borderValue=255)
    paper = float(np.median(warped))  # 종이색 — 대부분이 빈 종이라 중앙값이 곧 종이

    layout = sheet_layout(definition)
    answers, marks = [], []
    for item in layout["items"]:
        fills = [_fill_of(warped, option["x"], item["y"], paper) for option in layout["options"]]
        lowest = min(fills)
        relative = [fill - lowest for fill in fills]  # 줄에서 가장 옅은 것 기준 — 인쇄된 테두리 · 조명은 네 칸에 똑같이 들어가니 빠진다
        order = sorted(range(len(fills)), key=lambda index: relative[index], reverse=True)
        best, second = order[0], order[1] if len(order) > 1 else None
        if relative[best] < MARK_MIN:
            status, value = "blank", None
        elif second is not None and relative[second] >= MARK_MIN and relative[second] >= relative[best] * SECOND_RATIO:
            status, value = "unclear", None
        else:
            status, value = "read", layout["options"][best]["value"]
        answers.append({"no": item["no"], "value": value, "status": status, "fills": [round(fill, 2) for fill in fills]})
        for option in layout["options"]:
            marks.append({"no": item["no"], "value": option["value"], "x": option["x"] * PX_PER_MM, "y": item["y"] * PX_PER_MM, "r": BUBBLE_R * PX_PER_MM})

    ok, encoded = cv2.imencode(".jpg", warped, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if not ok:
        raise SheetError("사진을 처리하지 못했습니다.")
    return Reading(definition["id"], answers, base64.b64encode(encoded.tobytes()).decode("ascii"), width, height, marks)
