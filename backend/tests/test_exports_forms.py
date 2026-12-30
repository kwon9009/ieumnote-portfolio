from io import BytesIO

from openpyxl import load_workbook

from app.models import AuditLog, FormTemplate
from app.services.forms import default_spec

FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


def form(client, headers, kind):
    response = client.get(f"/api/exports/forms/{kind}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def put(client, headers, kind, spec):
    return client.put(f"/api/exports/forms/{kind}", json=spec, headers=headers)


def case_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def sheet_rows(content: bytes) -> list[list]:
    return [[cell.value for cell in row] for row in load_workbook(BytesIO(content)).active.iter_rows()]


def shown_labels(spec, group=0):
    return [field["label"] for field in spec["groups"][group]["fields"] if field["show"]]


def test_default_forms_are_the_official_ones(client, login_as):
    me = login_as("test@school.kr")
    ledger = form(client, me, "ledger")
    assert ledger["is_default"]
    assert ledger["updated_by"] is None
    assert ledger["updated_at"] is None
    assert "p.80" in ledger["basis"]
    assert shown_labels(ledger["spec"]) == [
        "연번",
        "상담 일시",
        "NEIS 상담현황 상담제목",
        "(학교)-학년-반",
        "성명",
        "중분류",
        "상담구분",
        "상담의견",
        "조치계획",
    ]
    assert [field["over"] for field in ledger["spec"]["groups"][0]["fields"] if field["show"]] == [
        None,
        None,
        None,
        "내담자",
        "내담자",
        "상담주제",
        "상담주제",
        None,
        None,
    ]
    assert [field["label"] for field in ledger["spec"]["groups"][0]["fields"] if not field["show"]] == [
        "상담대상",
        "상담방법",
        "상담 시간(분)",
        "상담 고유번호",
    ]
    assert ledger["sources"]["name"] == {"label": "성명", "group": "columns", "wide": False}
    assert ledger["spec"]["title"] == "상담관리대장"
    record = form(client, me, "record")
    assert shown_labels(record["spec"]) == [
        "상담회기",
        "상담일시",
        "상담방법",
        "상담대상",
        "상담유형",
        "상담영역",
        "상담주제",
        "상담내용",
        "향후계획",
        "작성자",
    ]
    assert record["sources"]["content"]["wide"] is True
    assert record["sources"]["method"]["wide"] is False
    assert record["spec"]["title"] == "학생 상담 기록"
    cert = form(client, me, "certificate")
    assert [group["label"] for group in cert["spec"]["groups"]] == ["1. 인적 사항", "2. 상담 확인 내용"]
    assert shown_labels(cert["spec"], 1) == [
        "상담 확인서 요청 관련 기관 및 문서 번호",
        "상담 일시",
        "상담기관 및 상담장소",
        "주요상담내용",
        "참고사항",
    ]
    assert cert["spec"]["texts"] == {
        "confirm": "위와 같이 상담하였음을 확인합니다.",
        "signer": "확인자",
        "head": "학교장",
    }
    assert cert["text_labels"]["confirm"] == "확인 문장"
    assert client.get("/api/exports/forms/neis", headers=me).status_code == 404
    assert client.get("/api/exports/forms/ledger").status_code == 401


def test_saved_form_is_shared_and_drives_the_ledger_title_and_file(client, login_as, db):
    me = login_as("test@school.kr")
    spec = default_spec("ledger")
    spec["title"] = "상담 일지 대장"
    fields = spec["groups"][0]["fields"]
    fields[2]["show"] = False
    fields[7]["label"] = "상담 요지"
    fields[9]["show"] = True
    fields[3]["over"] = "학생"
    fields[4]["over"] = "학생"
    fields.append({"source": None, "label": "비고", "show": True, "over": None})

    saved = put(client, me, "ledger", spec)

    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["is_default"] is False
    assert body["updated_by"] == "테스트상담사"
    assert body["updated_at"] is not None
    assert body["spec"]["title"] == "상담 일지 대장"
    assert shown_labels(body["spec"]) == [
        "연번",
        "상담 일시",
        "(학교)-학년-반",
        "성명",
        "중분류",
        "상담구분",
        "상담 요지",
        "조치계획",
        "상담대상",
        "비고",
    ]
    assert form(client, login_as("other@school.kr"), "ledger")["spec"]["title"] == "상담 일지 대장"
    assert db.query(FormTemplate).count() == 1

    a07 = case_of(client, me, "2-1-07")
    assert (
        client.post(
            f"/api/cases/{a07['latest_case']['id']}/notes",
            json={**FULL, "held_at": "2026-09-01T14:00:00", "next_plan": "수면 기록 확인"},
            headers=me,
        ).status_code
        == 201
    )
    ledger = client.get("/api/exports/ledger", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).json()
    assert ledger["title"] == "2026년 9월 상담 일지 대장"
    assert ledger["rows"][0]["target"] == "학생"
    assert ledger["rows"][0]["method"] == "대면"
    file = client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)
    rows = sheet_rows(file.content)
    assert rows[0][0] == "2026년 9월 상담 일지 대장"
    assert rows[2] == [
        "연번",
        "상담 일시",
        "(학교)-학년-반",
        "성명",
        "중분류",
        "상담구분",
        "상담 요지",
        "조치계획",
        "상담대상",
        "비고",
    ]
    assert rows[3] == [
        1,
        "2026.09.01.(화) 14:00~14:45",
        "2-1",
        "강하루",
        "개인상담",
        "학업",
        "학업 관련 개인상담",
        "수면 기록 확인",
        "학생",
        None,
    ]
    hidden = client.post(
        "/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30", "hide_names": True}, headers=me
    )
    assert sheet_rows(hidden.content)[3][3] is None
    audits = db.query(AuditLog).filter(AuditLog.action == "edit_form").all()
    assert len(audits) == 1
    assert audits[0].target_type == "form"
    assert audits[0].detail == "ledger 양식 고침"


def test_record_form_ignores_over_and_certificate_keeps_default_texts_when_missing(client, login_as):
    me = login_as("test@school.kr")
    spec = default_spec("record")
    spec["groups"][0]["fields"][0]["over"] = "묶음"
    spec["groups"][0]["fields"][9]["show"] = False
    body = put(client, me, "record", spec).json()
    assert body["spec"]["groups"][0]["fields"][0]["over"] is None
    assert not body["is_default"]
    cert = default_spec("certificate")
    cert["texts"] = {"confirm": "위 학생이 상담받았음을 확인합니다."}
    cert["groups"][1]["label"] = "2. 확인 내용"
    body = put(client, me, "certificate", cert).json()
    assert body["spec"]["texts"] == {
        "confirm": "위 학생이 상담받았음을 확인합니다.",
        "signer": "확인자",
        "head": "학교장",
    }
    assert body["spec"]["groups"][1]["label"] == "2. 확인 내용"


def test_bad_forms_are_refused_and_nothing_is_saved(client, login_as, db):
    me = login_as("test@school.kr")
    base = default_spec("ledger")
    fields = base["groups"][0]["fields"]

    def with_fields(extra):
        return {**base, "groups": [{**base["groups"][0], "fields": fields + extra}]}

    twice = put(client, me, "ledger", with_fields([{"source": "no", "label": "또 연번", "show": True, "over": None}]))
    assert twice.status_code == 422
    assert "두 번" in twice.json()["detail"]
    unknown = put(
        client, me, "ledger", with_fields([{"source": "phone", "label": "연락처", "show": True, "over": None}])
    )
    assert unknown.status_code == 422
    assert "없는 항목" in unknown.json()["detail"]
    hidden = {**base, "groups": [{**base["groups"][0], "fields": [{**field, "show": False} for field in fields]}]}
    none = put(client, me, "ledger", hidden)
    assert none.status_code == 422
    assert "표시 항목" in none.json()["detail"]
    wrong = put(client, me, "ledger", default_spec("certificate"))
    assert wrong.status_code == 422
    assert "구분" in wrong.json()["detail"]
    blank = put(client, me, "ledger", with_fields([{"source": None, "label": "  ", "show": True, "over": None}]))
    assert blank.status_code == 422
    text = put(client, me, "certificate", {**default_spec("certificate"), "texts": {"stamp": "직인"}})
    assert text.status_code == 422
    assert "없는 문구" in text.json()["detail"]
    no_label = default_spec("certificate")
    no_label["groups"][0]["label"] = ""
    assert put(client, me, "certificate", no_label).status_code == 422
    assert put(client, me, "neis", base).status_code == 404
    assert form(client, me, "ledger")["is_default"]
    assert db.query(FormTemplate).count() == 0
    assert db.query(AuditLog).filter(AuditLog.action == "edit_form").count() == 0


def test_reset_and_saving_the_default_removes_the_row(client, login_as, db):
    me = login_as("test@school.kr")
    spec = default_spec("certificate")
    spec["texts"]["confirm"] = "위 학생이 상담받았음을 확인합니다."
    spec["groups"][1]["fields"].append({"source": None, "label": "담당 교사", "show": True, "over": None})
    assert put(client, me, "certificate", spec).json()["is_default"] is False
    assert [row.kind for row in db.query(FormTemplate).all()] == ["certificate"]

    reset = client.delete("/api/exports/forms/certificate", headers=me)

    assert reset.status_code == 200
    assert reset.json()["is_default"] is True
    assert reset.json()["spec"] == default_spec("certificate")
    assert db.query(FormTemplate).count() == 0
    assert [row.detail for row in db.query(AuditLog).filter(AuditLog.action == "edit_form").order_by(AuditLog.id)] == [
        "certificate 양식 고침",
        "certificate 기본 양식으로",
    ]
    again = put(client, me, "certificate", default_spec("certificate"))
    assert again.status_code == 200
    assert again.json()["is_default"] is True
    assert db.query(FormTemplate).count() == 0
    assert client.delete("/api/exports/forms/certificate", headers=me).json()["is_default"] is True
