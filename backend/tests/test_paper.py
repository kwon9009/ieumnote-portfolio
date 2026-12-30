"""종이 검사지의 배치와 사진 판독. 실제 사진 대신 배치표대로 그린 그림을 쓴다."""

import base64

import cv2
import numpy as np
import pytest

from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.paper import (
    BUBBLE_R,
    DICTIONARY,
    HEADER_GAP,
    INSTRUCTION_LINE,
    INSTRUCTION_TOP,
    PX_PER_MM,
    RETIRED_MARKER_IDS,
    SheetError,
    _instruction_lines,
    header_height,
    is_printable,
    marker_bits,
    read_sheet,
    row_height,
    sheet_layout,
    text_width,
)

ME = "test@school.kr"
OTHER = "other@school.kr"
DEFINITIONS = {definition["id"]: definition for definition in read_definitions()}
GAD = DEFINITIONS["gad_7"]
PHQ = DEFINITIONS["phq_a"]
ALL_SEVEN = {1: 0, 2: 1, 3: 2, 4: 3, 5: 0, 6: 3, 7: 1}


@pytest.fixture
def assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def render(layout, fills, scale=8, mark="fill"):
    """배치표대로 검사지를 그린다(회색조, scale px/mm)."""
    width, height = round(layout["page_width"] * scale), round(layout["page_height"] * scale)
    image = np.full((height, width), 255, np.uint8)
    for marker in layout["markers"]:
        size = round(marker["size"] * scale)
        tile = cv2.aruco.generateImageMarker(DICTIONARY, marker["id"], size, borderBits=1)
        x, y = round(marker["x"] * scale), round(marker["y"] * scale)
        image[y : y + size, x : x + size] = tile
    radius = round(layout["bubble_radius"] * scale)
    pen = max(2, round(0.6 * scale))
    for item in layout["items"]:
        cy = round(item["y"] * scale)
        cv2.putText(
            image,
            f"{item['no']}. item text goes here",
            (round(layout["text_x"] * scale), cy + round(1.5 * scale)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.045 * scale,
            0,
            max(1, scale // 4),
        )
        chosen = fills.get(item["no"])
        values = chosen if isinstance(chosen, list) else [chosen]
        for option in layout["options"]:
            cx = round(option["x"] * scale)
            cv2.circle(image, (cx, cy), radius, 0, max(1, round(0.25 * scale)))
            if option["value"] not in values:
                continue
            if mark == "fill":
                cv2.circle(image, (cx, cy), radius - 1, 0, -1)
            elif mark == "x":
                d = round(radius * 0.7)
                cv2.line(image, (cx - d, cy - d), (cx + d, cy + d), 0, pen)
                cv2.line(image, (cx - d, cy + d), (cx + d, cy - d), 0, pen)
            elif mark == "check":
                d = round(radius * 0.6)
                cv2.polylines(image, [np.int32([[cx - d, cy], [cx - d // 3, cy + d], [cx + d, cy - d]])], False, 0, pen)
    return image


def photo(image, warp=True, jpeg=True):
    """비스듬히 찍은 사진처럼 만든다. warp=False면 스캐너로 읽은 것처럼 반듯하다."""
    if warp:
        height, width = image.shape
        source = np.float32([[0, 0], [width, 0], [0, height], [width, height]])
        target = np.float32([[130, 90], [width - 70, 50], [70, height - 50], [width - 150, height - 130]])
        image = cv2.warpPerspective(image, cv2.getPerspectiveTransform(source, target), (width, height), borderValue=90)
        image = (image.astype(np.float32) * 0.85).astype(np.uint8)
        image = cv2.GaussianBlur(image, (3, 3), 0)
    ok, encoded = cv2.imencode(".jpg" if jpeg else ".png", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    return encoded.tobytes()


def answers_of(reading):
    return {answer["no"]: (answer["status"], answer["value"]) for answer in reading.answers}


def test_printable_only_when_the_definition_allows_it():
    assert is_printable(GAD)
    assert is_printable(PHQ)
    assert not is_printable({**PHQ, "print_allowed": False})
    assert not is_printable({**GAD, "print_allowed": True, "items": GAD["items"] * 3})
    with pytest.raises(SheetError):
        sheet_layout({**PHQ, "print_allowed": False})


def test_layout_has_four_markers_options_and_items_in_mm():
    layout = sheet_layout(GAD)
    assert [marker["id"] for marker in layout["markers"]] == [20, 21, 22, 23]
    assert all(
        len(marker["bits"]) == 6 and all(len(row) == 6 for row in marker["bits"]) for marker in layout["markers"]
    )
    assert all(all(bit == 1 for bit in marker["bits"][0]) for marker in layout["markers"])
    assert [option["value"] for option in layout["options"]] == [0, 1, 2, 3]
    xs = [option["x"] for option in layout["options"]]
    assert xs == sorted(xs)
    assert xs[-1] < layout["page_width"] - 12
    assert [item["no"] for item in layout["items"]] == list(range(1, 8))
    assert layout["items"][-1]["y"] < layout["page_height"] - 20
    assert layout["footer"].endswith("이음노트 검사지 v3")
    assert "Pfizer" in layout["footer"]
    assert "·" not in layout["footer"]
    assert layout["instruction"].endswith("✓ 표시하세요.")
    # 보기 이름이 여러 줄로 접히면 그만큼 첫 문항이 내려간다
    assert layout["header_height"] == pytest.approx(4.4 + 3 * 3.75 + 1.5)
    assert layout["header_top"] + layout["header_height"] == pytest.approx(layout["row_top"])
    assert layout["header_top"] >= INSTRUCTION_TOP + 2 * INSTRUCTION_LINE + HEADER_GAP - 0.01
    assert layout["row_top"] == 71.4
    assert layout["row_height"] == 11.0
    assert layout["text_width"] == 114.5
    assert [item["y"] for item in layout["items"]] == pytest.approx([71.4 + 11 * index + 5.5 for index in range(7)])
    assert layout["title"] == "GAD-7 불안 검사지"


def test_long_instruction_moves_the_rows_down_and_can_make_a_sheet_unprintable():
    short, long = sheet_layout(GAD), sheet_layout({**GAD, "instruction": "가" * 200 + "\n" + "나" * 100})
    lines = _instruction_lines(long["instruction"])
    assert short["row_top"] == 71.4
    assert lines == 9
    assert long["row_top"] == pytest.approx(
        INSTRUCTION_TOP + lines * INSTRUCTION_LINE + HEADER_GAP + header_height(GAD), abs=0.11
    )
    assert long["items"][0]["y"] - short["items"][0]["y"] == pytest.approx(long["row_top"] - 71.4, abs=0.11)
    assert [option["x"] for option in long["options"]] == [option["x"] for option in short["options"]]
    ptsd = sheet_layout(DEFINITIONS["pc_ptsd_5"])
    assert _instruction_lines(ptsd["instruction"]) == 6
    assert "\n" in ptsd["instruction"]
    assert len(ptsd["items"]) == 5
    assert ptsd["row_top"] == pytest.approx(
        INSTRUCTION_TOP + 6 * INSTRUCTION_LINE + HEADER_GAP + ptsd["header_height"], abs=0.11
    )
    assert 80 < ptsd["row_top"] < 90
    assert ptsd["header_height"] == pytest.approx(4.4 + 3.75 + 1.5)
    assert is_printable({**GAD, "items": GAD["items"] * 2})
    assert not is_printable({**GAD, "instruction": "가" * 1200, "items": GAD["items"] * 2})


def test_row_height_and_text_width_follow_the_items_and_the_options():
    phq9, ptsd, phq_a = sheet_layout(DEFINITIONS["phq_9"]), sheet_layout(DEFINITIONS["pc_ptsd_5"]), sheet_layout(PHQ)
    assert phq9["row_height"] == 19.0
    assert phq_a["row_height"] == 14.0
    assert ptsd["row_height"] == 14.0
    assert ptsd["text_width"] == 148.5 > phq9["text_width"] == 114.5
    assert [round(b["y"] - a["y"], 2) for a, b in zip(phq9["items"], phq9["items"][1:])] == [19.0] * 8
    assert phq9["items"][-1]["y"] + 9.5 <= 268
    assert ptsd["items"][-1]["y"] < 160
    assert row_height({**GAD, "items": [{"no": 1, "text": "가" * 80}]}) == 19.0
    assert text_width(GAD) == 114.5
    assert not is_printable({**GAD, "items": [{"no": no, "text": "가" * 80} for no in range(1, 13)]})
    assert is_printable({**GAD, "items": [{"no": no, "text": "가" * 20} for no in range(1, 13)]})


def test_marker_bits_print_and_read_back_as_the_same_id():
    detector = cv2.aruco.ArucoDetector(DICTIONARY, cv2.aruco.DetectorParameters())
    for marker_id in range(20, 36):
        bits = np.array(marker_bits(marker_id), np.uint8)
        tile = cv2.resize((1 - bits) * 255, (120, 120), interpolation=cv2.INTER_NEAREST)
        canvas = cv2.copyMakeBorder(tile, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
        _corners, ids, _rejected = detector.detectMarkers(canvas)
        assert ids is not None
        assert ids.ravel().tolist() == [marker_id]


def test_layout_endpoint(client, login_as, assessments):
    me = login_as(ME)
    response = client.get("/api/assessments/gad_7/sheet", headers=me)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assessment_id"] == "gad_7"
    assert len(body["markers"]) == 4
    assert len(body["items"]) == 7
    assert body["template_version"] == 3
    assert body["header_top"] + body["header_height"] == pytest.approx(body["row_top"])
    assert body["row_height"] >= 11
    assert len(client.get("/api/assessments/phq_a/sheet", headers=me).json()["items"]) == 9
    assert client.get("/api/assessments/nope/sheet", headers=me).status_code == 404
    assert client.get("/api/assessments/gad_7/sheet").status_code == 401


@pytest.mark.parametrize("mark", ["fill", "x", "check"])
@pytest.mark.parametrize("warp", [False, True])
def test_reads_every_marked_circle(mark, warp):
    reading = read_sheet(photo(render(sheet_layout(GAD), ALL_SEVEN, mark=mark), warp=warp), [GAD, PHQ])
    assert reading.assessment_id == "gad_7"
    assert answers_of(reading) == {no: ("read", value) for no, value in ALL_SEVEN.items()}
    assert (reading.width, reading.height) == (210 * PX_PER_MM, 297 * PX_PER_MM)
    flattened = cv2.imdecode(np.frombuffer(base64.b64decode(reading.image), np.uint8), cv2.IMREAD_GRAYSCALE)
    assert flattened.shape == (reading.height, reading.width)
    assert len(reading.marks) == 7 * 4
    assert reading.marks[0]["r"] == pytest.approx(BUBBLE_R * PX_PER_MM)


def test_blank_and_double_marks_are_left_for_the_counselor():
    fills = {**ALL_SEVEN, 2: None, 5: [1, 2]}
    reading = read_sheet(photo(render(sheet_layout(GAD), fills)), [GAD, PHQ])
    answers = answers_of(reading)
    assert answers[2] == ("blank", None)
    assert answers[5] == ("unclear", None)
    assert all(answers[no] == ("read", value) for no, value in ALL_SEVEN.items() if no not in (2, 5))


def test_light_pencil_marks_still_count():
    image = render(sheet_layout(GAD), ALL_SEVEN)
    image[image == 0] = 110
    assert answers_of(read_sheet(photo(image), [GAD, PHQ])) == {no: ("read", value) for no, value in ALL_SEVEN.items()}


def test_photo_without_markers_or_of_another_sheet_is_refused():
    with pytest.raises(SheetError, match="표식을 찾지 못했습니다"):
        read_sheet(photo(np.full((1200, 900), 230, np.uint8)), [GAD, PHQ])
    with pytest.raises(SheetError, match="읽을 수 없습니다"):
        read_sheet(b"not an image at all", [GAD, PHQ])
    layout = sheet_layout(GAD)
    three = render(layout, ALL_SEVEN)
    marker = layout["markers"][3]
    size = round(marker["size"] * 8)
    three[
        round(marker["y"] * 8) : round(marker["y"] * 8) + size, round(marker["x"] * 8) : round(marker["x"] * 8) + size
    ] = 255
    with pytest.raises(SheetError, match="찾은 표식 3개"):
        read_sheet(photo(three), [GAD, PHQ])
    # 이전 버전의 마커로 인쇄한 검사지는 문항의 위치가 달라 새로 인쇄하라고 알린다
    old = sheet_layout({**GAD, "print_marker_id": RETIRED_MARKER_IDS[0]})
    with pytest.raises(SheetError, match="지난 판"):
        read_sheet(photo(render(old, ALL_SEVEN)), [GAD, PHQ])


def student_id_of(client, headers, code):
    return next(row["id"] for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def start(client, headers, assessment_id="gad_7", mode="paper", code="2-1-07"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": mode}
    response = client.post("/api/runs", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload(client, headers, run_id, data, name="sheet.jpg", kind="image/jpeg"):
    return client.post(f"/api/runs/{run_id}/scan", files={"file": (name, data, kind)}, headers=headers)


def test_scan_fills_answers_and_saves_nothing(client, login_as, assessments):
    me = login_as(ME)
    run_id = start(client, me)
    response = upload(client, me, run_id, photo(render(sheet_layout(GAD), ALL_SEVEN)))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assessment_id"] == "gad_7"
    assert {answer["no"]: answer["value"] for answer in body["answers"]} == ALL_SEVEN
    assert all(answer["status"] == "read" and len(answer["fills"]) == 4 for answer in body["answers"])
    assert body["width"] == 1050
    assert body["image"].startswith("/9j/")
    assert client.get(f"/api/runs/{run_id}/form", headers=me).json()["answers"] == []


def test_scan_refuses_wrong_sheet_mode_size_and_strangers(client, login_as, assessments):
    me = login_as(ME)
    gad_sheet = photo(render(sheet_layout(GAD), ALL_SEVEN))
    phq_run = start(client, me, assessment_id="phq_a")
    response = upload(client, me, phq_run, gad_sheet)
    assert response.status_code == 422
    assert response.json()["detail"] == "이 사진은 GAD-7 검사지입니다. 지금 입력하는 검사는 PHQ-A입니다."
    onscreen = start(client, me, mode="onscreen")
    assert upload(client, me, onscreen, gad_sheet).status_code == 409
    run_id = start(client, me)
    assert (
        upload(client, me, run_id, b"plain text", name="note.txt", kind="text/plain").json()["detail"]
        == "사진 파일을 읽을 수 없습니다. JPG나 PNG로 업로드해 주세요."
    )
    assert (
        upload(client, me, run_id, b"\0" * (15 * 1024 * 1024 + 1)).json()["detail"] == "사진이 너무 큽니다 (15MB까지)."
    )
    assert (
        client.post(f"/api/runs/{run_id}/scan", files={"file": ("sheet.jpg", gad_sheet, "image/jpeg")}).status_code
        == 401
    )
    other = login_as(OTHER)
    assert upload(client, other, run_id, gad_sheet).status_code == 404
    for no, value in ALL_SEVEN.items():
        client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": value}, headers=me)
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204
    assert upload(client, me, run_id, gad_sheet).status_code == 409
