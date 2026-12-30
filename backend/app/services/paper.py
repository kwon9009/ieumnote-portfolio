"""종이 검사지의 배치와 사진 판독.

인쇄와 판독이 같은 배치표(sheet_layout)를 쓴다. 단위는 mm.
사진은 네 귀퉁이의 ArUco 마커로 평평하게 편 뒤, 동그라미 안이 얼마나 어두운지로 고른 보기를 찾는다.
사진은 저장하지 않는다.
"""

import base64
from dataclasses import dataclass

import cv2
import numpy as np

from .scoring import options_of

TEMPLATE_VERSION = 3  # 배치를 바꾸면 올린다. 옛 검사지를 새 배치로 읽지 않도록 마커 id도 새로 정한다

PAGE_W, PAGE_H = 210.0, 297.0  # A4
MARKER = 12.0  # 마커 한 변
MARKER_MARGIN = 12.0  # 프린터가 찍지 못하는 가장자리(4~5mm) 밖으로
MAX_ITEMS = 18  # 한 장에 들어가는 문항 수
TEXT_X, TEXT_GAP = 14.0, 3.0  # 문항 글의 왼쪽 위치, 보기 칸과의 간격
ROW_TOP, ROW_H = 66.0, 11.0  # 첫 문항의 위치, 문항 줄의 높이
ITEM_UNIT = 4.0  # 한글 한 글자의 너비 추정값(10.5pt). 줄 수를 적게 세지 않도록 넉넉하게
ITEM_LINE = 5.0  # 문항 글 한 줄의 높이
ROW_PAD = 4.0  # 문항 위아래 여백의 합
OPTION_LABEL_W = 17.0  # assessment-sheet.css의 .sheet-option 너비와 같아야 한다
OPTION_UNIT = 3.2  # 보기 글자의 너비 추정값(8.5pt)
OPTION_VALUE_H, OPTION_LINE = 4.4, 3.75  # 보기 값의 높이, 보기 이름 한 줄의 높이
HEADER_GAP, HEADER_PAD = 2.0, 1.5  # 안내문과 보기 사이, 보기와 첫 문항 사이
INSTRUCTION_TOP = 41.0  # assessment-sheet.css의 .sheet-instruction 위치와 같아야 한다
INSTRUCTION_LINE = 5.6  # 안내문 한 줄의 높이
INSTRUCTION_W = 182.0  # assessment-sheet.css의 .sheet-instruction 너비와 같아야 한다
INSTRUCTION_UNIT = 4.5  # 안내문 글자의 너비 추정값(11pt)
ROWS_BOTTOM = 268.0  # 아래쪽 마커(273mm부터)와 겹치지 않는 위치
MARK_HINT = "해당하는 동그라미를 칠하거나 ✓ 표시하세요."
OPTION_RIGHT_X, OPTION_GAP = 191.0, 17.0  # 마지막 보기 동그라미의 중심, 보기 사이 간격
BUBBLE_R = 2.3  # 동그라미 반지름. OMR 카드의 칸과 비슷한 크기
PX_PER_MM = 5  # 편 사진에서 1mm에 해당하는 픽셀 수
MAX_SIDE = 2400  # 큰 사진은 줄여서 읽는다
SAMPLE_R = 0.85  # 동그라미에서 살펴볼 범위(반지름의 비율). 인쇄된 테두리는 뺀다
INK_DELTA = 60  # 종이보다 이만큼 어두우면 표시한 것으로 본다. 연필도 잡히는 값
# 가장 옅은 동그라미보다 이만큼 더 차 있어야 표시로 본다. 체크 표시는 0.15~0.2, 칠하면 0.8 이상
MARK_MIN = 0.12
SECOND_RATIO = 0.5  # 두 번째로 짙은 동그라미가 첫 번째의 이 비율을 넘으면 둘 이상 표시한 것으로 본다

# 검사마다 마커 4개를 쓴다(print_marker_id부터)
DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
RETIRED_MARKER_IDS = range(4, 20)  # 예전 배치의 검사지에 쓴 id


class SheetError(ValueError):
    """사진을 읽지 못한 이유."""


def is_printable(definition: dict) -> bool:
    """인쇄용 검사지를 만들 수 있는 검사인지. 사용 조건을 확인했고(print_allowed) 한 장에 들어가야 한다."""
    items = definition.get("items", [])
    return (
        definition.get("print_allowed") is True
        and isinstance(definition.get("print_marker_id"), int)
        # 문항마다 보기가 다른 검사는 이 양식으로 그릴 수 없다
        and not any(item.get("options") for item in items)
        and len(items) <= MAX_ITEMS
        and first_row_top(definition) + row_height(definition) * len(items) <= ROWS_BOTTOM
    )


def has_interview_sheet(definition: dict) -> bool:
    """면담 검사지가 있는 검사인지."""
    return isinstance(definition.get("interview_sheet"), dict)


def interview_sheet(definition: dict) -> dict:
    """면담 검사지에 찍을 내용.

    응답 입력 화면과 같은 보기를 쓰므로 종이에 적은 답을 그대로 옮겨 입력할 수 있다.
    """
    if not has_interview_sheet(definition):
        raise SheetError("인쇄용 검사지가 없는 검사입니다.")
    sheet = definition["interview_sheet"]
    items = []
    for item in definition["items"]:
        followup = item.get("followup") or {}
        items.append(
            {
                "no": item["no"],
                "text": item["text"],
                "options": [
                    {
                        "label": option["label"],
                        "followup": followup.get("label")
                        if option["value"] in (followup.get("values") or [])
                        else None,
                    }
                    for option in options_of(definition, item["no"])
                ],
            }
        )
    return {
        "assessment_id": definition["id"],
        "title": sheet["title"],
        "gate": definition["gate"]["text"],
        "gate_options": [option["label"] for option in definition["scale"]],
        "gate_note": sheet["gate_note"],
        "items": items,
        "source": definition.get("print_source") or "",
    }


def sheet_instruction(definition: dict) -> str:
    """검사지의 안내문. 표시하는 방법을 한 문장 덧붙인다."""
    return f"{(definition.get('instruction') or '').strip()} {MARK_HINT}".strip()


def _instruction_lines(text: str) -> int:
    return _wrapped_lines(text, INSTRUCTION_W, INSTRUCTION_UNIT)


def _tenth_up(value: float) -> float:
    """0.1mm 단위로 올린다."""
    return -(-round(value * 100) // 10) / 10


def _units(text: str) -> float:
    """글의 너비를 한글 글자 수로 센다. 영문, 숫자, 공백은 0.55로 본다."""
    return sum(1.0 if ord(char) >= 0x1100 else 0.55 for char in text)


def _wrapped_lines(text: str, width: float, unit: float) -> int:
    """너비가 width(mm)인 칸에서 글이 몇 줄이 되는지."""
    return sum(max(1, -(-int(_units(paragraph) * unit * 100) // int(width * 100))) for paragraph in text.split("\n"))


def _instruction_bottom(definition: dict) -> float:
    return INSTRUCTION_TOP + _instruction_lines(sheet_instruction(definition)) * INSTRUCTION_LINE


def header_height(definition: dict) -> float:
    """보기 줄의 높이(mm). 줄바꿈이 가장 많은 보기에 맞춘다."""
    lines = max(_wrapped_lines(option["label"], OPTION_LABEL_W - 1.0, OPTION_UNIT) for option in definition["scale"])
    return round(OPTION_VALUE_H + lines * OPTION_LINE + HEADER_PAD, 2)


def first_row_top(definition: dict) -> float:
    """첫 문항의 위치(mm). 안내문이나 보기 이름이 길면 그만큼 내려간다."""
    return max(ROW_TOP, _tenth_up(_instruction_bottom(definition) + HEADER_GAP + header_height(definition)))


def header_top(definition: dict) -> float:
    """보기 줄의 위치(mm)."""
    return round(first_row_top(definition) - header_height(definition), 2)


def text_width(definition: dict) -> float:
    """문항 글 칸의 너비(mm)."""
    first_x = _option_x(len(definition["scale"]))[0]
    return round(first_x - OPTION_LABEL_W / 2 - TEXT_GAP - TEXT_X, 1)


def row_height(definition: dict) -> float:
    """문항 줄의 높이(mm)."""
    width = text_width(definition) - 2.0  # assessment-sheet.css의 .sheet-item padding-right
    lines = (
        max(_wrapped_lines(f"{item['no']}. {item['text']}", width, ITEM_UNIT) for item in definition["items"])
        if definition.get("items")
        else 1
    )
    return max(ROW_H, round(lines * ITEM_LINE + ROW_PAD, 1))


def marker_ids(definition: dict) -> list[int]:
    """마커 id. 왼쪽 위, 오른쪽 위, 왼쪽 아래, 오른쪽 아래 순."""
    base = definition["print_marker_id"]
    return [base, base + 1, base + 2, base + 3]


def marker_bits(marker_id: int) -> list[list[int]]:
    """마커를 6×6 격자로 바꾼다(1이 검정). 화면이 이 값대로 그린다."""
    # 격자 한 칸이 1픽셀이 되는 크기
    image = cv2.aruco.generateImageMarker(DICTIONARY, marker_id, 6, borderBits=1)
    return [[int(value == 0) for value in row] for row in image.tolist()]


def _marker_centers() -> list[tuple[float, float]]:
    half = MARKER / 2
    near, far_x, far_y = MARKER_MARGIN + half, PAGE_W - MARKER_MARGIN - half, PAGE_H - MARKER_MARGIN - half
    return [(near, near), (far_x, near), (near, far_y), (far_x, far_y)]


def _option_x(count: int) -> list[float]:
    return [OPTION_RIGHT_X - (count - 1 - index) * OPTION_GAP for index in range(count)]


def sheet_layout(definition: dict) -> dict:
    """검사지의 배치표. 화면은 이 값(mm)대로 그리고 read_sheet는 이 값대로 읽는다."""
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
            {
                "id": marker_id,
                "x": cx - MARKER / 2,
                "y": cy - MARKER / 2,
                "size": MARKER,
                "bits": marker_bits(marker_id),
            }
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
        "items": [
            {"no": item["no"], "text": item["text"], "y": round(top + row_h * index + row_h / 2, 2)}
            for index, item in enumerate(definition["items"])
        ],
        "template_version": TEMPLATE_VERSION,
    }


@dataclass
class Reading:
    """사진 한 장의 판독 결과."""

    assessment_id: str
    answers: list[dict]  # {"no", "value", "status": "read" | "blank" | "unclear", "fills"}
    image: str  # 평평하게 편 검사지(JPEG, base64)
    width: int
    height: int
    marks: list[dict]  # 동그라미의 위치(픽셀)


def _decode(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SheetError("사진 파일을 읽을 수 없습니다. JPG나 PNG로 업로드해 주세요.")
    height, width = image.shape
    longest = max(height, width)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        image = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    return image


def _find_markers(gray: np.ndarray) -> dict[int, tuple[float, float]]:
    """{마커 id: 사진에서의 중심점}."""
    detector = cv2.aruco.ArucoDetector(DICTIONARY, cv2.aruco.DetectorParameters())
    corners, ids, _rejected = detector.detectMarkers(gray)
    found: dict[int, tuple[float, float]] = {}
    if ids is not None:
        for marker_id, quad in zip(ids.ravel().tolist(), corners):
            center = quad[0].mean(axis=0)
            found[marker_id] = (float(center[0]), float(center[1]))
    return found


def _fill_of(warped: np.ndarray, cx: float, cy: float, paper: float) -> float:
    """동그라미 안에서 칠해진 픽셀의 비율(0~1)."""
    radius = BUBBLE_R * SAMPLE_R * PX_PER_MM
    x, y = round(cx * PX_PER_MM), round(cy * PX_PER_MM)
    size = round(radius)
    patch = warped[max(y - size, 0) : y + size + 1, max(x - size, 0) : x + size + 1]
    ys, xs = np.ogrid[-size : size + 1, -size : size + 1]
    mask = (xs * xs + ys * ys) <= radius * radius
    mask = mask[: patch.shape[0], : patch.shape[1]]
    inside = patch[mask]
    if inside.size == 0:
        return 0.0
    return float((inside < paper - INK_DELTA).mean())


def read_sheet(data: bytes, definitions: list[dict]) -> Reading:
    """사진에서 응답을 읽는다. 어느 검사지인지는 마커 id로 알아낸다. 읽지 못하면 SheetError."""
    gray = _decode(data)
    found = _find_markers(gray)
    definition = next((one for one in definitions if is_printable(one) and set(marker_ids(one)) <= found.keys()), None)
    if definition is None:
        if not found:
            raise SheetError("검사지의 네 귀퉁이 표식을 찾지 못했습니다. 종이 전체가 들어가게, 그늘 없이 찍어 주세요.")
        if len(found) >= 4 and all(marker_id in RETIRED_MARKER_IDS for marker_id in found):
            raise SheetError(
                "지난 판(v2까지)으로 인쇄한 검사지입니다. 문항 자리가 달라 읽을 수 없으니 새로 인쇄한 검사지로 실시해 주세요."
            )
        raise SheetError(f"네 귀퉁이 표식이 다 보이게 찍어 주세요. (찾은 표식 {len(found)}개)")

    source = np.float32([found[marker_id] for marker_id in marker_ids(definition)])
    target = np.float32([(x * PX_PER_MM, y * PX_PER_MM) for x, y in _marker_centers()])
    matrix = cv2.getPerspectiveTransform(source, target)
    width, height = round(PAGE_W * PX_PER_MM), round(PAGE_H * PX_PER_MM)
    warped = cv2.warpPerspective(gray, matrix, (width, height), flags=cv2.INTER_AREA, borderValue=255)
    paper = float(np.median(warped))  # 대부분이 빈 종이라 중앙값이 종이색이다

    layout = sheet_layout(definition)
    answers, marks = [], []
    for item in layout["items"]:
        fills = [_fill_of(warped, option["x"], item["y"], paper) for option in layout["options"]]
        lowest = min(fills)
        # 가장 옅은 동그라미를 기준으로 보면 인쇄된 테두리와 조명의 영향이 함께 빠진다
        relative = [fill - lowest for fill in fills]
        order = sorted(range(len(fills)), key=lambda index: relative[index], reverse=True)
        best, second = order[0], order[1] if len(order) > 1 else None
        if relative[best] < MARK_MIN:
            status, value = "blank", None
        elif second is not None and relative[second] >= MARK_MIN and relative[second] >= relative[best] * SECOND_RATIO:
            status, value = "unclear", None
        else:
            status, value = "read", layout["options"][best]["value"]
        answers.append(
            {"no": item["no"], "value": value, "status": status, "fills": [round(fill, 2) for fill in fills]}
        )
        for option in layout["options"]:
            marks.append(
                {
                    "no": item["no"],
                    "value": option["value"],
                    "x": option["x"] * PX_PER_MM,
                    "y": item["y"] * PX_PER_MM,
                    "r": BUBBLE_R * PX_PER_MM,
                }
            )

    ok, encoded = cv2.imencode(".jpg", warped, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if not ok:
        raise SheetError("사진을 처리하지 못했습니다.")
    return Reading(definition["id"], answers, base64.b64encode(encoded.tobytes()).decode("ascii"), width, height, marks)
