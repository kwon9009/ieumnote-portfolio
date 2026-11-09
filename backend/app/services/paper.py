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

TEMPLATE_VERSION = 2  # 배치표가 바뀌면 올린다 — 검사지 바닥에 찍힌다. 배치가 바뀌면 표식 id도 새로 받아야 옛 검사지를 새 표로 읽지 않는다.
# v2(F18-d): 지시문이 길면 첫 문항 줄이 내려간다(first_row_top). 지시문이 두 줄 안인 GAD-7 · PHQ-9 · PHQ-A는 v1과 같은 자리라 이미 인쇄한 검사지도 그대로 읽힌다

PAGE_W, PAGE_H = 210.0, 297.0  # A4 세로
MARKER = 12.0  # 표식 한 변
MARKER_MARGIN = 12.0  # 종이 끝에서 표식까지 — 프린터가 못 찍는 가장자리(보통 4~5mm) 밖
MAX_ITEMS = 18  # 한 장에 들어가는 문항 수 — 더 길면 인쇄용 검사지를 만들지 않는다
TEXT_X, TEXT_W = 14.0, 112.0  # 문항 글 칸
ROW_TOP, ROW_H = 66.0, 11.0  # 첫 문항 줄 위쪽(지시문이 짧을 때), 줄 높이
INSTRUCTION_TOP = 41.0  # 지시문 위쪽 — index.css .sheet-instruction의 top과 같다
INSTRUCTION_LINE = 5.6  # 지시문 한 줄 높이(11pt × 1.45)
INSTRUCTION_CHARS = 40  # 지시문 한 줄에 드는 글자 수의 보수적 추정 — 182mm ÷ 한글 11pt(약 3.9mm) ≈ 46이지만, 실제 줄 수가 추정을 넘지 않게 적게 잡는다
INSTRUCTION_GAP = 10.0  # 지시문 끝 ~ 첫 문항 줄 위: 보기 이름 줄(값 + 이름, 약 8mm)이 들어간다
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


class SheetError(ValueError):
    """사진을 읽지 못한 이유 — 상담사에게 그대로 보여 준다."""


def is_printable(definition: dict) -> bool:
    """인쇄용 검사지를 만들 수 있는 검사인가: 정의 파일이 허용했고(print_allowed, 결정 29 ② — 한국어판 · 사용 조건을 확인한 검사만), 표식 id가 있고, 한 장에 들어간다."""
    items = definition.get("items", [])
    return (definition.get("print_allowed") is True and isinstance(definition.get("print_marker_id"), int)
            and len(items) <= MAX_ITEMS and first_row_top(definition) + ROW_H * len(items) <= ROWS_BOTTOM)  # 지시문이 길면 그만큼 문항이 덜 들어간다


def sheet_instruction(definition: dict) -> str:
    """검사지에 찍는 지시문 = 정의의 지시문 + 표시 방법 한 문장. 정의의 줄바꿈은 단락으로 남는다(PC-PTSD-5의 외상 경험 질문)."""
    return f"{(definition.get('instruction') or '').strip()} {MARK_HINT}".strip()


def _instruction_lines(text: str) -> int:
    return sum(max(1, -(-len(paragraph) // INSTRUCTION_CHARS)) for paragraph in text.split("\n"))


def first_row_top(definition: dict) -> float:
    """첫 문항 줄의 위쪽(mm): 지시문이 두 줄 안이면 ROW_TOP(66), 길면 지시문 아래로 내린다 — PC-PTSD-5처럼 지시문이 여섯 줄이면 글자가 겹쳤다(F18-d)."""
    bottom = INSTRUCTION_TOP + _instruction_lines(sheet_instruction(definition)) * INSTRUCTION_LINE
    return max(ROW_TOP, round(bottom + INSTRUCTION_GAP, 1))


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
    top = first_row_top(definition)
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
        "text_width": TEXT_W,
        "row_height": ROW_H,
        "row_top": top,
        "items": [{"no": item["no"], "text": item["text"], "y": top + ROW_H * index + ROW_H / 2} for index, item in enumerate(definition["items"])],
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
