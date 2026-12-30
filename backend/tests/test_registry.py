from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from sample_interview import ASSESSMENTS_DIR

from app.models import AuditLog
from app.services.builtin_assessments import sync_builtin_assessments
from app.services.scoring import check_definition, item_score, score

SCALE = [
    {"value": 0, "label": "전혀 아니다"},
    {"value": 1, "label": "가끔 그렇다"},
    {"value": 2, "label": "자주 그렇다"},
    {"value": 3, "label": "항상 그렇다"},
]
ITEMS = [
    {"text": "요즘 잠을 잘 잤다", "reverse": True, "crisis_min": None},
    {"text": "이유 없이 불안했다", "reverse": False, "crisis_min": None},
    {"text": "사라지고 싶다고 생각했다", "reverse": False, "crisis_min": 1},
]
BANDS = [
    {"min": 0, "max": 4, "label": "낮음", "guidance": "관찰"},
    {"min": 5, "max": 9, "label": "높음", "guidance": "상담 개입 검토"},
]
FULL = {
    "name": "우리 학교 마음 체크",
    "topic": "정서",
    "target": "중학생",
    "minutes": 2,
    "instruction": "지난 한 주를 떠올리며 고르세요.",
    "scale": SCALE,
    "items": ITEMS,
    "bands": BANDS,
    "cutoff": 5,
    "cutoff_note": "학교 자체 기준",
    "missing": {"method": "none"},
    "license": {"source": "own", "basis": "학교 자체 제작 설문", "confirmed": True},
    "visibility": "private",
    "status": "active",
}


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def post(client, headers, body):
    return client.post("/api/assessments/registry", json=body, headers=headers)


def put(client, headers, assessment_id, body):
    return client.put(f"/api/assessments/registry/{assessment_id}", json=body, headers=headers)


def usable_ids(client, headers):
    return [row["id"] for row in client.get("/api/assessments", headers=headers).json()]


def student_id_of(client, headers, code):
    return next(row["id"] for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def test_draft_can_be_empty_and_is_listed_but_not_usable(client, login_as, db):
    me = login_as("test@school.kr")
    made = post(client, me, {"name": "초안"})
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["id"].startswith("reg_")
    assert body["status"] == "draft"
    assert body["mine"]
    assert body["locked"] is False
    assert body["run_count"] == 0
    assert body["scale"] == []
    assert body["items"] == []
    assert body["missing"] == {"method": "none", "max_missing": None, "source": ""}
    assert body["version"] == "1"
    listing = client.get("/api/assessments/registry", headers=me).json()
    assert [row["id"] for row in listing["builtin"]] == [
        "cats_2",
        "gad_7",
        "pc_ptsd_5",
        "phq_9",
        "phq_a",
        "sample_interview",
    ]
    assert [row["printable"] for row in listing["builtin"]] == [False, True, True, True, True, False]
    assert [row["id"] for row in listing["builtin"] if row["interview_sheet"]] == ["sample_interview"]
    assert [(row["name"], row["status"], row["owner_name"], row["mine"]) for row in listing["registered"]] == [
        ("초안", "draft", "테스트상담사", True)
    ]
    assert body["id"] not in usable_ids(client, me)
    assert client.get("/api/assessments/registry").status_code == 401
    assert [row.detail for row in db.query(AuditLog).filter(AuditLog.action == "edit_assessment")] == [
        f"{body['id']} 초안 저장"
    ]


def test_registering_checks_the_definition_and_the_license(client, login_as):
    me = login_as("test@school.kr")
    cases = [
        ({**FULL, "license": {**FULL["license"], "confirmed": False}}, "사용권 확인에 표시", "confirmed"),
        ({**FULL, "license": {"source": None, "basis": "", "confirmed": True}}, "출처 종류를 골라", "source"),
        ({**FULL, "license": {"source": "public", "basis": "", "confirmed": True}}, "출처 또는 허락 근거를", "basis"),
        (
            {**FULL, "license": {"source": "permitted", "basis": " ", "confirmed": True}},
            "출처 또는 허락 근거를",
            "basis",
        ),
        ({**FULL, "instruction": ""}, "안내문을 적어", "instruction"),
        ({**FULL, "items": []}, "문항이 하나는", "items"),
        (
            {
                **FULL,
                "bands": [
                    {"min": 0, "max": 3, "label": "낮음", "guidance": ""},
                    {"min": 5, "max": 9, "label": "높음", "guidance": ""},
                ],
            },
            "구간이 끊기거나 겹침",
            "bands",
        ),
        ({**FULL, "bands": [{"min": 0, "max": 9, "label": "", "guidance": ""}]}, "구간 이름이 비어", "bands"),
        ({**FULL, "items": [{**ITEMS[2], "crisis_min": 7}]}, "기준 값이 보기에 없음", "items"),
        ({**FULL, "cutoff": 30}, "절단점이 점수 범위 밖", "cutoff"),
        (
            {**FULL, "missing": {"method": "prorate", "max_missing": 1, "source": ""}},
            "무응답 규칙의 근거",
            "missing_source",
        ),
        ({**FULL, "scale": [SCALE[0]]}, "보기는 둘 이상", "scale"),
    ]
    for body, words, field in cases:
        response = post(client, me, body)
        detail = response.json()["detail"]
        assert response.status_code == 422 and words in detail["message"], (words, response.text)
        assert any(problem["field"] == field and words in problem["message"] for problem in detail["problems"]), (
            field,
            detail,
        )
    several = post(
        client,
        me,
        {**FULL, "name": "", "instruction": "", "license": {"source": None, "basis": "", "confirmed": False}},
    ).json()["detail"]
    assert [problem["field"] for problem in several["problems"]] == ["name", "instruction", "source", "confirmed"]
    assert (
        several["message"]
        == "검사명을 적어 주세요. / 안내문을 적어 주세요. / 출처 종류를 골라 주세요. / 사용권 확인에 표시해 주세요."
    )
    assert client.get("/api/assessments/registry", headers=me).json()["registered"] == []
    assert post(client, me, {**FULL, "scale": SCALE * 3}).status_code == 422


def test_registered_assessment_is_usable_by_visibility(client, login_as):
    me, other = login_as("test@school.kr"), login_as("other@school.kr")
    body = post(client, me, FULL).json()
    assert body["status"] == "active"
    assert body["license"] == {
        "source": "own",
        "basis": "학교 자체 제작 설문",
        "confirmed": True,
    }
    assert (
        post(
            client,
            me,
            {**FULL, "name": "근거 없는 자체 설문", "license": {"source": "own", "basis": "", "confirmed": True}},
        ).status_code
        == 201
    )
    mine = next(row for row in client.get("/api/assessments", headers=me).json() if row["id"] == body["id"])
    assert (
        mine["name"],
        mine["item_count"],
        mine["has_crisis_item"],
        mine["builtin"],
        mine["printable"],
        mine["topic"],
    ) == ("우리 학교 마음 체크", 3, True, False, False, "정서")
    assert body["id"] not in usable_ids(client, other)
    seen = client.get(f"/api/assessments/registry/{body['id']}", headers=other).json()
    assert seen["mine"] is False
    assert seen["owner_name"] == "테스트상담사"
    assert put(client, other, body["id"], {**FULL, "visibility": "shared"}).status_code == 403
    assert put(client, me, body["id"], {**FULL, "visibility": "shared"}).status_code == 200
    assert body["id"] in usable_ids(client, other)
    assert put(client, me, body["id"], {**FULL, "status": "retired"}).status_code == 200
    assert body["id"] not in usable_ids(client, me)
    assert body["id"] not in usable_ids(client, other)
    assert client.get("/api/assessments/registry/phq_a", headers=me).status_code == 404


def test_structure_is_locked_after_a_run_and_reverse_scoring_reaches_the_result(client, login_as, db):
    me = login_as("test@school.kr")
    body = post(client, me, FULL).json()
    run = client.post(
        "/api/runs",
        json={"student_id": student_id_of(client, me, "2-1-07"), "assessment_id": body["id"], "mode": "onscreen"},
        headers=me,
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    assert put(client, me, body["id"], {**FULL, "items": ITEMS[:2]}).status_code == 409
    assert (
        put(
            client,
            me,
            body["id"],
            {**FULL, "scale": SCALE[:3], "bands": [{"min": 0, "max": 6, "label": "전체", "guidance": ""}]},
        ).status_code
        == 409
    )
    renamed = put(
        client,
        me,
        body["id"],
        {
            **FULL,
            "name": "마음 체크 2",
            "visibility": "shared",
            "license": {**FULL["license"], "basis": "자체 제작, 교감 결재"},
        },
    )
    assert renamed.status_code == 200
    assert renamed.json()["locked"] is True
    assert renamed.json()["run_count"] == 1
    assert renamed.json()["version"] == "1"
    for no, value in ((1, 0), (2, 2), (3, 1)):
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": value}, headers=me).status_code == 204
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204
    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert detail["total_score"] == 6
    assert detail["band_label"] == "높음"
    assert detail["crisis_flag"] is True
    assert detail["max_score"] == 9
    assert [item["score"] for item in detail["items"]] == [3, 2, 1]
    assert [item["crisis_item"] for item in detail["items"]] == [False, False, True]
    assert client.delete(f"/api/assessments/registry/{body['id']}", headers=me).status_code == 409


def test_draft_delete_and_version_bump(client, login_as):
    me = login_as("test@school.kr")
    draft = post(client, me, {**FULL, "status": "draft"}).json()
    assert (
        put(
            client,
            me,
            draft["id"],
            {
                **FULL,
                "status": "draft",
                "items": ITEMS[:2],
                "bands": [{"min": 0, "max": 6, "label": "전체", "guidance": ""}],
            },
        ).json()["version"]
        == "2"
    )
    assert (
        put(
            client,
            me,
            draft["id"],
            {
                **FULL,
                "status": "draft",
                "name": "다른 이름",
                "items": ITEMS[:2],
                "bands": [{"min": 0, "max": 6, "label": "전체", "guidance": ""}],
            },
        ).json()["version"]
        == "2"
    )
    assert client.delete(f"/api/assessments/registry/{draft['id']}", headers=me).status_code == 204
    assert client.get(f"/api/assessments/registry/{draft['id']}", headers=me).status_code == 404
    assert client.delete(f"/api/assessments/registry/{draft['id']}", headers=me).status_code == 404


def test_reverse_scoring_in_the_engine():
    definition = {
        "id": "x",
        "name": "x",
        "instruction": "x",
        "scale": [{"value": 1, "label": "a"}, {"value": 2, "label": "b"}, {"value": 4, "label": "c"}],
        "items": [
            {"no": 1, "text": "a", "reverse": True, "crisis_flag": False},
            {"no": 2, "text": "b", "crisis_flag": True},
        ],
        "scoring": {"method": "sum", "min_score": 2, "max_score": 8, "bands": [{"min": 2, "max": 8, "label": "전체"}]},
        "crisis_rule": [{"trigger": "item_response", "item_no": 2, "min_response": 4}],
    }
    check_definition(definition)
    assert (item_score(definition, 1, 1), item_score(definition, 1, 4), item_score(definition, 2, 1)) == (4, 1, 1)
    result = score(definition, [{"no": 1, "value": 1}, {"no": 2, "value": 4}])
    assert (result.total, result.item_scores, result.crisis_items) == (8, {1: 4, 2: 4}, [2])
    definition["items"][0]["reverse"] = "yes"
    with pytest.raises(Exception, match="역채점 표시"):
        check_definition(definition)


def filled_workbook(
    items,
    options=((0, "전혀"), (1, "가끔"), (2, "자주")),
    info=(("검사명", "엑셀 검사"), ("대략 시간(분)", 3), ("안내문", "솔직하게 고르세요.")),
):
    book = Workbook()
    sheet = book.active
    sheet.title = "검사"
    for row in info:
        sheet.append(list(row))
    options_sheet = book.create_sheet("보기")
    options_sheet.append(["값", "이름"])
    for row in options:
        options_sheet.append(list(row))
    items_sheet = book.create_sheet("문항")
    items_sheet.append(["번호", "문항", "역채점(O)", "위기 문항 기준값"])
    for row in items:
        items_sheet.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def test_template_and_import(client, login_as):
    me = login_as("test@school.kr")
    template = client.get("/api/assessments/import/template", headers=me)
    assert template.status_code == 200
    assert template.headers["content-type"].startswith("application/vnd.openxmlformats")
    book = load_workbook(BytesIO(template.content))
    assert book.sheetnames == ["검사", "보기", "문항"]
    assert [cell.value for cell in book["문항"][1]] == [
        "번호",
        "문항",
        "역채점(O)",
        "위기 문항 기준값",
    ]

    data = filled_workbook(
        [(1, "잠을 잘 잤다", "O", None), (2, None, None, None), (3, "불안했다", None, 2), (4, "  ", "", "")]
    )
    response = client.post(
        "/api/assessments/import", files={"file": ("mine.xlsx", data, "application/octet-stream")}, headers=me
    )
    assert response.status_code == 200, response.text
    got = response.json()
    assert (got["name"], got["minutes"], got["instruction"], got["topic"]) == (
        "엑셀 검사",
        3,
        "솔직하게 고르세요.",
        None,
    )
    assert got["scale"] == [{"value": 0, "label": "전혀"}, {"value": 1, "label": "가끔"}, {"value": 2, "label": "자주"}]
    assert got["items"] == [
        {"text": "잠을 잘 잤다", "reverse": True, "crisis_min": None},
        {"text": "불안했다", "reverse": False, "crisis_min": 2},
    ]
    assert got["notes"] == ["문항 2개, 보기 3개, 역채점 1문항, 위기 문항 1"]
    assert client.get("/api/assessments/registry", headers=me).json()["registered"] == []

    bad = client.post(
        "/api/assessments/import",
        files={"file": ("x.xlsx", filled_workbook([(1, "a", None, 9)]), "application/octet-stream")},
        headers=me,
    )
    assert bad.status_code == 422
    assert "보기에 없습니다" in bad.json()["detail"]
    assert (
        client.post("/api/assessments/import", files={"file": ("x.csv", b"1,a\n", "text/csv")}, headers=me).status_code
        == 422
    )
    assert (
        client.post(
            "/api/assessments/import",
            files={"file": ("x.xlsx", b"PK\x03\x04broken", "application/octet-stream")},
            headers=me,
        ).status_code
        == 422
    )
    empty = client.post(
        "/api/assessments/import",
        files={"file": ("x.xlsx", filled_workbook([]), "application/octet-stream")},
        headers=me,
    )
    assert empty.status_code == 422
    assert "문항이 없습니다" in empty.json()["detail"]
