import ast
import importlib.util
import json
import operator
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import warnings
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, true
from sqlalchemy.exc import StatementError

from app import check_encryption, main
from app.core import crypto
from app.core.clock import now_kst
from app.core.encrypted_types import (
    JSON_BLOCK,
    EncryptedBytes,
    EncryptedJSON,
    EncryptedText,
    EncryptedType,
    EncryptedValue,
)
from app.database import Base, make_engine
from app.models import (
    AssessmentRun,
    Case,
    Counselor,
    DrawingImage,
    DrawingRecord,
    ExternalResult,
    Memo,
    RiskAlert,
    ScheduleItem,
    SchoolSeal,
    SessionNote,
    Student,
    Transcript,
)
from app.routers.runs import add_crisis_alert, add_skip_alert
from app.services.builtin_assessments import ASSESSMENTS_DIR, sync_builtin_assessments

BACKEND = Path(__file__).resolve().parents[1]
MIGRATION = BACKEND / "alembic" / "versions" / "e1f2a3b4c5d6_encrypt_sensitive_columns.py"
SECRET = "SECRET-7f3a 학생이 말한 비밀"

# 칸의 AAD와 종류. AAD를 바꾸면 이미 저장한 값을 풀 수 없다
EXPECTED = {
    "session_notes.content": ("text",),
    "session_notes.next_plan": ("text",),
    "cases.summary": ("text",),
    "cases.risk_level": ("value", str, 16, False, False),
    "assessment_runs.responses": ("json", 256),
    "assessment_runs.total_score": ("value", int, 16, True, False),
    "assessment_runs.band_label": ("value", str, 160, True, True),
    "assessment_runs.crisis_flag": ("value", bool, 16, False, False),
    "risk_alerts.detail": ("value", str, 512, False, True),
    "memos.content": ("text",),
    "schedule_items.note": ("text",),
    "schedule_items.title": ("text",),
    "students.concern_group": ("value", str, 16, True, False),
    "students.suicide_risk": ("value", bool, 16, False, False),
    "external_results.summary": ("text",),
    "external_results.scores": ("json", 256),
    "session_notes.neis_type": ("value", str, 64, True, False),
    "session_notes.neis_line": ("text",),
    "schedule_items.neis_line": ("text",),
    "students.phone": ("text",),
    "students.guardians": ("json", 256),
    "students.agencies": ("json", 256),
    "cases.formulation": ("json", 256),
    "students.memo": ("text",),
    "students.recording_consent_note": ("text",),
    "transcripts.file_name": ("text",),
    "transcripts.segments": ("json", 256),
    "drawing_records.inquiry": ("json", 256),
    "drawing_records.observation": ("text",),
    "drawing_records.opinion": ("text",),
    "drawing_images.data": ("bytes",),
    "school_seals.data": ("bytes",),
}
LATER = {
    "session_notes.neis_type",
    "session_notes.neis_line",
    "schedule_items.neis_line",
    "students.phone",
    "students.guardians",
    "students.agencies",
    "cases.formulation",
    "students.memo",
    "students.recording_consent_note",
    "transcripts.file_name",
    "transcripts.segments",
    "drawing_records.inquiry",
    "drawing_records.observation",
    "drawing_records.opinion",
    "drawing_images.data",
    "school_seals.data",
}


def spec_of(column_type: EncryptedType) -> tuple:
    if isinstance(column_type, EncryptedValue):
        return ("value", column_type.value_type, column_type.block, column_type.nullable, column_type.grow)
    if isinstance(column_type, EncryptedJSON):
        return ("json", column_type.block)
    if isinstance(column_type, EncryptedBytes):
        return ("bytes",)
    return ("text",)


def types_by_aad() -> dict[str, EncryptedType]:
    return {column_type.aad: column_type for _table, _column, column_type in check_encryption.encrypted_columns()}


def raw(db_path: Path, sql: str, *params) -> list:
    """SQLAlchemy 타입을 거치지 않고 DB에서 읽은 값."""
    with sqlite3.connect(db_path) as con:
        return con.execute(sql, params).fetchall()


def other_key_token(data: bytes, aad: str) -> str:
    """다른 DATA_KEY로 만든 암호문."""
    return crypto.encrypt(data, aad, key=crypto.derive_key(secrets.token_bytes(32), b"ieumnote/field/v1"))


def load_migration():
    spec = importlib.util.spec_from_file_location("encrypt_sensitive_columns", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_encrypted_columns_are_the_fixed_list():
    columns = check_encryption.encrypted_columns()
    assert len(columns) == len(EXPECTED) == 32
    assert {column_type.aad: spec_of(column_type) for _table, _column, column_type in columns} == EXPECTED
    assert all(column_type.aad == f"{table}.{column}" for table, column, column_type in columns)


def test_migration_list_matches_the_model():
    migration = load_migration()
    listed = {}
    for table, column, kind in migration.COLUMNS:
        listed[f"{table}.{column}"] = (
            ("text",)
            if kind == migration.TEXT
            else ("json", migration.JSON_BLOCK)
            if kind == migration.JSON
            else ("value", *kind)
        )
    assert len(migration.COLUMNS) == len(listed)
    assert listed == {aad: spec for aad, spec in EXPECTED.items() if aad not in LATER}
    assert migration.JSON_BLOCK == JSON_BLOCK


def test_every_column_round_trips_and_is_stored_encrypted(db, tmp_path):
    sync_builtin_assessments(db)
    db.commit()
    me = db.query(Counselor).filter_by(email="test@school.kr").one()
    student = db.query(Student).filter_by(name="강하루").one()
    case = db.get(Case, 1)
    student.concern_group, student.suicide_risk = "priority", True
    guardians = [{"relation": "어머니", "name": "이름 " + SECRET, "phone": "010-0000-1107"}]
    agencies = [
        {
            "kind": "wee_center",
            "name": "기관 " + SECRET,
            "contact": None,
            "phone": "02-000-0000",
            "referred_on": "2026-06-30",
            "note": None,
        }
    ]
    student.phone, student.guardians, student.agencies = "010-0000-0107", guardians, agencies
    case.summary = "요약 " + SECRET
    case.formulation = {"presenting": "호소 " + SECRET}
    student.memo = "학생 메모 " + SECRET
    student.recording_consent_note = "녹음 범위 " + SECRET
    note = SessionNote(
        case_id=case.id,
        counselor_id=me.id,
        held_at=datetime(2026, 10, 29, 10),
        content="내용 " + SECRET,
        next_plan="계획 " + SECRET,
        neis_type="자해 및 자살",
        neis_line="나이스 한 줄 " + SECRET,
    )
    responses = [
        {"no": 1, "value": 2, "at": "2026-10-29T10:00:00", "note": "덧붙인 말 " + SECRET},
        {"no": 9, "skipped": True, "at": "2026-10-29T10:01:00"},
    ]
    run = AssessmentRun(
        student_id=student.id,
        assessment_id="phq_a",
        mode="onscreen",
        started_at=datetime(2026, 10, 29, 10),
        responses=responses,
        total_score=27,
        band_label="다소 심한 수준",
        crisis_flag=True,
    )
    db.add_all([note, run])
    db.flush()
    alert = RiskAlert(
        student_id=student.id,
        run_id=run.id,
        item_no=9,
        source="assessment_item",
        detail="PHQ-A 9번 문항 1주일 이상(2점)",
    )
    memo = Memo(counselor_id=me.id, content="메모 " + SECRET)
    item = ScheduleItem(
        counselor_id=me.id,
        kind="meeting",
        title="Wee센터 연계 회의, 2-1-07 강하루",
        note="일정 메모 " + SECRET,
        starts_at=datetime(2026, 11, 2, 10),
        neis_group="교내외 의뢰",
        neis_type="외부 전문가 상담의뢰",
        neis_line="의뢰 한 줄 " + SECRET,
    )
    outside = ExternalResult(
        student_id=student.id,
        test_name="MMPI-A",
        administered_at=datetime(2026, 9, 1),
        scores=[{"scale": "D", "t": 71}],
        summary="해석 " + SECRET,
        recorded_by=me.id,
    )
    segments = [
        {
            "no": 1,
            "start": 0.0,
            "end": 3.2,
            "speaker": "student",
            "text": "발화 " + SECRET,
            "flag": False,
            "done": False,
        }
    ]
    transcript = Transcript(
        note_id=note.id,
        counselor_id=me.id,
        source="audio",
        status="done",
        file_name="파일 " + SECRET + ".m4a",
        segments=segments,
    )
    drawing = DrawingRecord(
        student_id=student.id,
        counselor_id=me.id,
        kind="htp",
        tested_on=date(2026, 11, 9),
        layout="separate",
        inquiry={"house": "이 집에는 누가 사나요? " + SECRET},
        observation="관찰 " + SECRET,
        opinion="소견 " + SECRET,
    )
    db.add_all([alert, memo, item, outside, transcript, drawing])
    db.flush()
    picture = DrawingImage(
        record_id=drawing.id,
        part="house",
        content_type="image/png",
        size=20,
        data=b"\x89PNG\r\n\x1a\n" + SECRET.encode("utf-8"),
    )
    seal = SchoolSeal(
        id=1,
        content_type="image/png",
        size=20,
        data=b"\x89PNG\r\n\x1a\n" + ("직인 " + SECRET).encode("utf-8"),
        uploaded_by=me.id,
        uploaded_at=datetime(2026, 12, 9, 21),
    )
    db.add_all([picture, seal])
    db.commit()
    ids = {
        "note": note.id,
        "run": run.id,
        "alert": alert.id,
        "memo": memo.id,
        "item": item.id,
        "outside": outside.id,
        "student": student.id,
        "transcript": transcript.id,
        "drawing": drawing.id,
        "picture": picture.id,
    }
    db.expire_all()

    back = {
        "students.concern_group": db.get(Student, ids["student"]).concern_group,
        "students.suicide_risk": db.get(Student, ids["student"]).suicide_risk,
        "students.phone": db.get(Student, ids["student"]).phone,
        "students.guardians": db.get(Student, ids["student"]).guardians,
        "students.agencies": db.get(Student, ids["student"]).agencies,
        "cases.risk_level": db.get(Case, 1).risk_level,
        "cases.summary": db.get(Case, 1).summary,
        "cases.formulation": db.get(Case, 1).formulation,
        "students.memo": db.get(Student, ids["student"]).memo,
        "session_notes.content": db.get(SessionNote, ids["note"]).content,
        "session_notes.next_plan": db.get(SessionNote, ids["note"]).next_plan,
        "session_notes.neis_type": db.get(SessionNote, ids["note"]).neis_type,
        "session_notes.neis_line": db.get(SessionNote, ids["note"]).neis_line,
        "assessment_runs.responses": db.get(AssessmentRun, ids["run"]).responses,
        "assessment_runs.total_score": db.get(AssessmentRun, ids["run"]).total_score,
        "assessment_runs.band_label": db.get(AssessmentRun, ids["run"]).band_label,
        "assessment_runs.crisis_flag": db.get(AssessmentRun, ids["run"]).crisis_flag,
        "risk_alerts.detail": db.get(RiskAlert, ids["alert"]).detail,
        "memos.content": db.get(Memo, ids["memo"]).content,
        "schedule_items.title": db.get(ScheduleItem, ids["item"]).title,
        "schedule_items.note": db.get(ScheduleItem, ids["item"]).note,
        "schedule_items.neis_line": db.get(ScheduleItem, ids["item"]).neis_line,
        "external_results.scores": db.get(ExternalResult, ids["outside"]).scores,
        "external_results.summary": db.get(ExternalResult, ids["outside"]).summary,
        "students.recording_consent_note": db.get(Student, ids["student"]).recording_consent_note,
        "transcripts.file_name": db.get(Transcript, ids["transcript"]).file_name,
        "transcripts.segments": db.get(Transcript, ids["transcript"]).segments,
        "drawing_records.inquiry": db.get(DrawingRecord, ids["drawing"]).inquiry,
        "drawing_records.observation": db.get(DrawingRecord, ids["drawing"]).observation,
        "drawing_records.opinion": db.get(DrawingRecord, ids["drawing"]).opinion,
        "drawing_images.data": db.get(DrawingImage, ids["picture"]).data,
        "school_seals.data": db.get(SchoolSeal, 1).data,
    }
    wanted = {
        "students.concern_group": "priority",
        "students.suicide_risk": True,
        "cases.risk_level": "crisis",
        "cases.summary": "요약 " + SECRET,
        "students.phone": "010-0000-0107",
        "students.guardians": guardians,
        "students.agencies": agencies,
        "cases.formulation": {"presenting": "호소 " + SECRET},
        "students.memo": "학생 메모 " + SECRET,
        "session_notes.content": "내용 " + SECRET,
        "session_notes.next_plan": "계획 " + SECRET,
        "assessment_runs.responses": responses,
        "session_notes.neis_type": "자해 및 자살",
        "session_notes.neis_line": "나이스 한 줄 " + SECRET,
        "assessment_runs.total_score": 27,
        "assessment_runs.band_label": "다소 심한 수준",
        "assessment_runs.crisis_flag": True,
        "risk_alerts.detail": "PHQ-A 9번 문항 1주일 이상(2점)",
        "memos.content": "메모 " + SECRET,
        "schedule_items.title": "Wee센터 연계 회의, 2-1-07 강하루",
        "schedule_items.note": "일정 메모 " + SECRET,
        "schedule_items.neis_line": "의뢰 한 줄 " + SECRET,
        "external_results.scores": [{"scale": "D", "t": 71}],
        "external_results.summary": "해석 " + SECRET,
        "students.recording_consent_note": "녹음 범위 " + SECRET,
        "transcripts.file_name": "파일 " + SECRET + ".m4a",
        "transcripts.segments": segments,
        "drawing_records.inquiry": {"house": "이 집에는 누가 사나요? " + SECRET},
        "drawing_records.observation": "관찰 " + SECRET,
        "drawing_records.opinion": "소견 " + SECRET,
        "drawing_images.data": b"\x89PNG\r\n\x1a\n" + SECRET.encode("utf-8"),
        "school_seals.data": b"\x89PNG\r\n\x1a\n" + ("직인 " + SECRET).encode("utf-8"),
    }
    assert set(back) == set(EXPECTED)
    for aad, value in wanted.items():
        assert back[aad] == value and type(back[aad]) is type(value), aad

    path = tmp_path / "test.db"
    for table, column, _type in check_encryption.encrypted_columns():
        values = [value for (value,) in raw(path, f"SELECT {column} FROM {table}") if value is not None]
        assert values and all(crypto.is_token(value) for value in values), f"{table}.{column}"
    data = path.read_bytes()
    assert b"SECRET-7f3a" not in data
    assert "강하루".encode() in data
    sealed = raw(path, "SELECT responses FROM assessment_runs WHERE id = ?", ids["run"])[0][0]
    assert len(crypto.decrypt(sealed, "assessment_runs.responses")) % JSON_BLOCK == 0


def test_empty_is_null_only_for_free_text_and_json(client, login_as, db, tmp_path):
    sync_builtin_assessments(db)
    db.commit()
    headers = login_as("test@school.kr")
    student_id = db.query(Student).filter_by(name="강하루").one().id
    assert (
        client.patch(f"/api/students/{student_id}", json={"concern_group": "priority"}, headers=headers).status_code
        == 200
    )
    assert client.patch(f"/api/students/{student_id}", json={"concern_group": None}, headers=headers).status_code == 200
    run_id = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "phq_a", "mode": "onscreen"}, headers=headers
    ).json()["id"]
    db.execute(Student.__table__.insert().values(name="대량", school_year=2026, grade=1, class_no=9, number=9))
    db.commit()
    path = tmp_path / "test.db"

    for column in ("concern_group", "suicide_risk"):
        assert all(crypto.is_token(value) for (value,) in raw(path, f"SELECT {column} FROM students")), column
    total, band, crisis, responses = raw(
        path, "SELECT total_score, band_label, crisis_flag, responses FROM assessment_runs WHERE id = ?", run_id
    )[0]
    assert crypto.is_token(total)
    assert crypto.is_token(band)
    assert crypto.is_token(crisis)
    assert responses is None
    assert raw(path, "SELECT COUNT(*) FROM session_notes WHERE next_plan IS NULL")[0][0] == 3
    assert (
        raw(path, "SELECT COUNT(*) FROM cases WHERE summary IS NULL")[0][0]
        == raw(path, "SELECT COUNT(*) FROM cases")[0][0]
    )
    db.expire_all()
    assert db.get(Student, student_id).concern_group is None
    assert db.get(AssessmentRun, run_id).total_score is None


def test_short_values_have_one_ciphertext_length_per_column(db, tmp_path):
    scorings = [json.loads(path.read_text(encoding="utf-8"))["scoring"] for path in ASSESSMENTS_DIR.glob("*.json")]
    bands = [band["label"] for scoring in scorings for band in scoring.get("bands", []) + scoring.get("categories", [])]
    values = {
        "cases.risk_level": ["none", "watch", "elevated", "crisis"],
        "students.concern_group": [None, "general", "priority"],
        "students.suicide_risk": [False, True],
        "assessment_runs.crisis_flag": [False, True],
        "assessment_runs.total_score": [None, 0, 9, 27],
        "assessment_runs.band_label": [None, *bands],
    }
    types = types_by_aad()
    for aad, choices in values.items():
        assert len({len(types[aad].process_bind_param(value, None)) for value in choices}) == 1, aad

    sync_builtin_assessments(db)
    db.commit()
    student = db.query(Student).filter_by(name="강하루").one()
    this_year = now_kst().year
    for assessment_id in ("phq_a", "gad_7"):
        for mode, started in (("onscreen", now_kst()), ("paper", datetime(this_year - 1, 3, 2))):
            run = AssessmentRun(student_id=student.id, assessment_id=assessment_id, mode=mode, started_at=started)
            db.add(run)
            db.flush()
            for option in run.assessment.definition["scale"]:
                add_crisis_alert(db, run, option["value"] + 1, option["value"])
            add_skip_alert(db, run, 9)
    db.commit()
    path = tmp_path / "test.db"
    assert raw(path, "SELECT COUNT(*) FROM risk_alerts")[0][0] == 2 * 2 * (4 + 1)
    assert len({length for (length,) in raw(path, "SELECT length(detail) FROM risk_alerts")}) == 1
    db.expire_all()
    assert any(
        ", 종이(실시 " in alert.detail and f"{this_year - 1}년" in alert.detail for alert in db.query(RiskAlert).all()
    )


def test_long_labels_grow_instead_of_failing_a_crisis_save():
    types = types_by_aad()
    long_text = "아주 긴 등록 검사 이름 " * 30
    token = types["risk_alerts.detail"].process_bind_param(long_text, None)
    assert types["risk_alerts.detail"].process_result_value(token, None) == long_text
    assert (
        types["assessment_runs.band_label"].process_result_value(
            types["assessment_runs.band_label"].process_bind_param(long_text, None), None
        )
        == long_text
    )
    with pytest.raises(ValueError):
        types["cases.risk_level"].process_bind_param("x" * 40, None)


def test_sql_filters_on_encrypted_columns_fail_loudly(db):
    """암호문은 같은 값도 매번 달라서, SQL로 비교하면 오류 없이 0건이 된다."""
    with pytest.raises(TypeError, match="students.concern_group"):
        db.query(Student).filter(Student.concern_group == "priority").all()
    for make in [
        lambda: Student.suicide_risk.is_(True),
        lambda: Student.suicide_risk.is_(true()),
        lambda: Student.concern_group.is_(None),
        lambda: Student.concern_group.is_not(None),
        lambda: Case.risk_level.desc(),
        lambda: Case.risk_level.in_(["crisis"]),
        lambda: SessionNote.content.like("%x%"),
        lambda: AssessmentRun.total_score > 10,
        lambda: 1 + AssessmentRun.total_score,
        lambda: operator.eq(AssessmentRun.responses, None),
        lambda: AssessmentRun.responses.is_(True),
        lambda: RiskAlert.detail.contains("9번"),
    ]:
        with pytest.raises(TypeError):
            make()
    assert db.query(AssessmentRun).filter(AssessmentRun.responses.is_(None)).count() == 0
    assert db.query(Case).filter(Case.summary.is_not(None)).count() == 0


def test_app_code_never_puts_encrypted_columns_into_sql():
    attributes = {}
    for mapper in Base.registry.mappers:
        for prop in mapper.column_attrs:
            if isinstance(prop.columns[0].type, EncryptedType):
                attributes.setdefault(mapper.class_.__name__, []).append(prop.key)
    assert sum(len(keys) for keys in attributes.values()) == 32
    found = []
    for path in sorted((BACKEND / "app").rglob("*.py")):
        if path.name == "models.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        loader_args = {
            id(arg)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("load_only", "defer", "undefer")
            for arg in node.args
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.attr in attributes.get(node.value.id, ())
                and id(node) not in loader_args
            ):
                found.append((path.relative_to(BACKEND).as_posix(), f"{node.value.id}.{node.attr}", node.lineno))
    assert [(where, hit) for where, hit, _line in found] == [("app/routers/runs.py", "AssessmentRun.responses")]
    where, _hit, line = found[0]
    assert "AssessmentRun.responses.is_(None)" in (BACKEND / where).read_text(encoding="utf-8").splitlines()[line - 1]


def test_app_code_has_no_raw_sql_or_bulk_update_on_encrypted_columns():
    columns = check_encryption.encrypted_columns()
    names = {column for _table, column, _type in columns}
    in_sql = {f"{table}.{column}" for table, column, _type in columns} | {
        "concern_group",
        "suicide_risk",
        "risk_level",
        "next_plan",
        "responses",
        "total_score",
        "band_label",
        "crisis_flag",
    }
    found = []
    for path in sorted((BACKEND / "app").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            literals = [
                part.value
                for arg in node.args
                for part in ast.walk(arg)
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            ]
            if called in ("text", "exec_driver_sql"):
                sql = " ".join(literals)
                found += [
                    (path.name, node.lineno, name) for name in in_sql if re.search(r"\b" + re.escape(name) + r"\b", sql)
                ]
            if called in ("update", "values"):
                keys = set(literals) | {keyword.arg for keyword in node.keywords}
                found += [(path.name, node.lineno, key) for key in keys & names]
    assert found == []


def test_wrong_types_are_refused_with_type_names_only(db):
    student = db.query(Student).filter_by(name="강하루").one()
    sync_builtin_assessments(db)
    db.commit()
    cases = [
        (
            lambda: AssessmentRun(
                student_id=student.id,
                assessment_id="phq_a",
                mode="onscreen",
                started_at=datetime(2026, 10, 29),
                responses=[{"no": 1, "value": 2, "note": SECRET}],
                crisis_flag=1,
            ),
            "assessment_runs.crisis_flag",
        ),
        (
            lambda: AssessmentRun(
                student_id=student.id,
                assessment_id="phq_a",
                mode="onscreen",
                started_at=datetime(2026, 10, 29),
                responses=[{"no": 1, "value": 2, "note": SECRET}],
                total_score=True,
            ),
            "assessment_runs.total_score",
        ),
        (lambda: RiskAlert(student_id=student.id, source="assessment_item", detail=None), "risk_alerts.detail"),
    ]
    for make, aad in cases:
        db.add(make())
        with pytest.raises(StatementError) as caught:
            db.flush()
        message = str(caught.value)
        assert aad in message
        assert "SECRET" not in message
        assert "hide_parameters" in message
        assert "True" not in str(caught.value.orig)
        db.rollback()
    student = db.query(Student).filter_by(name="강하루").one()
    student.concern_group = 3
    with pytest.raises(StatementError, match="str 값만"):
        db.flush()
    db.rollback()


def test_moved_plain_or_other_key_values_do_not_open(db, tmp_path):
    path = tmp_path / "test.db"
    note_token = raw(path, "SELECT content FROM session_notes WHERE id = 1")[0][0]
    for bad in (note_token, SECRET, other_key_token(SECRET.encode("utf-8"), "cases.summary")):
        with sqlite3.connect(path) as con:
            con.execute("UPDATE cases SET summary = ? WHERE id = 1", (bad,))
        db.expire_all()
        with pytest.raises(crypto.DecryptError) as caught:
            db.get(Case, 1)
        assert "cases.summary" in str(caught.value)
        assert "SECRET" not in str(caught.value)
        assert caught.value.__context__ is None
    with sqlite3.connect(path) as con:
        con.execute("UPDATE cases SET summary = NULL WHERE id = 1")
    db.expire_all()
    assert db.get(Case, 1).summary is None


def test_db_file_holds_no_plaintext_of_what_the_counselor_wrote(client, login_as, db, tmp_path):
    sync_builtin_assessments(db)
    db.commit()
    headers = login_as("test@school.kr")
    student_id = db.query(Student).filter_by(name="강하루").one().id
    marks = {name: f"MARK-{name}-7f3a" for name in ("note", "plan", "summary", "memo", "title", "snote", "answer")}
    korean = "학생이 털어놓은 비밀 이야기"
    assert (
        client.post(
            "/api/cases/1/notes",
            json={"held_at": "2026-10-29T10:00:00", "content": marks["note"] + korean, "next_plan": marks["plan"]},
            headers=headers,
        ).status_code
        == 201
    )
    assert client.patch("/api/cases/1", json={"summary": marks["summary"]}, headers=headers).status_code == 200
    assert client.post("/api/memos", json={"content": marks["memo"]}, headers=headers).status_code == 201
    assert (
        client.post(
            "/api/schedule",
            json={"kind": "admin", "starts_at": "2026-11-02T10:00:00", "title": marks["title"], "note": marks["snote"]},
            headers=headers,
        ).status_code
        == 201
    )
    run_id = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "phq_a", "mode": "onscreen"}, headers=headers
    ).json()["id"]
    assert (
        client.put(
            f"/api/runs/{run_id}/answers/1", json={"value": 2, "note": marks["answer"] + korean}, headers=headers
        ).status_code
        == 204
    )

    data = (tmp_path / "test.db").read_bytes()
    assert [mark for mark in marks.values() if mark.encode("ascii") in data] == []
    assert korean.encode("utf-8") not in data
    assert json.dumps(korean)[1:-1].encode("ascii") not in data
    assert "강하루".encode() in data


def test_statement_cache_works_and_type_settings_are_part_of_the_key(db):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        db.query(Student).all()
        db.query(AssessmentRun).filter(AssessmentRun.responses.is_(None)).all()
        db.query(RiskAlert).all()
    keys = [
        EncryptedText("a.x"),
        EncryptedText("b.x"),
        EncryptedJSON("a.x"),
        EncryptedJSON("a.x", block=512),
        EncryptedValue("a.x", str),
        EncryptedValue("a.x", int),
        EncryptedValue("a.x", str, block=32),
        EncryptedValue("a.x", str, nullable=False),
        EncryptedValue("a.x", str, grow=True),
    ]
    assert len({column_type._static_cache_key for column_type in keys}) == len(keys)
    assert EncryptedJSON("a.x").hashable is False


def make_db(tmp_path: Path, name: str):
    engine = make_engine(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(engine)
    return engine


def startup_error(engine) -> str | None:
    with engine.connect() as connection:
        try:
            check_encryption.startup_check(connection)
        except RuntimeError as error:
            return str(error)
    return None


def test_startup_check_passes_on_good_empty_and_new_dbs(client, tmp_path):
    for engine in (
        make_engine(f"sqlite:///{tmp_path / 'test.db'}"),
        make_db(tmp_path, "empty.db"),
        make_engine(f"sqlite:///{tmp_path / 'new.db'}"),
    ):
        assert startup_error(engine) is None
        engine.dispose()


def test_startup_check_names_what_to_do(client, tmp_path):
    plain = make_db(tmp_path, "plain.db")
    with plain.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@b.kr', 'x', 'n', 'counselor')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)"
            )
        )
    message = startup_error(plain)
    assert "마이그레이션 전" in message
    assert "alembic upgrade head" in message

    wrong = make_db(tmp_path, "wrong.db")
    with wrong.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@b.kr', 'x', 'n', 'counselor')"
            )
        )
        connection.execute(
            text("INSERT INTO memos (counselor_id, content) VALUES (1, :c)"),
            {"c": other_key_token(SECRET.encode("utf-8"), "memos.content")},
        )
    message = startup_error(wrong)
    assert "DATA_KEY가 이 DB의 키가 아닙니다" in message

    path = tmp_path / "test.db"
    with sqlite3.connect(path) as con:
        con.execute("UPDATE cases SET summary = ? WHERE id = 2", (SECRET,))
    good = make_engine(f"sqlite:///{path}")
    message = startup_error(good)
    assert "마이그레이션은 끝났는데" in message
    assert "cases.summary 1줄" in message
    assert "alembic downgrade d0e1f2a3b4c5" in message
    with sqlite3.connect(path) as con:
        con.execute("UPDATE cases SET summary = NULL WHERE id = 2")
        con.execute("UPDATE session_notes SET content = ?", (other_key_token(b"x", "session_notes.content"),))
    message = startup_error(good)
    assert "DATA_KEY는 맞지만" in message
    assert "session_notes.content" in message
    assert "app.check_encryption" in message
    for text_ in (startup_error(plain), startup_error(wrong), message):
        assert "SECRET" not in text_
        assert crypto.PREFIX not in text_
    for engine in (plain, wrong, good):
        engine.dispose()


def mark_step(engine, step: str) -> None:
    """create_all로 만든 DB에 마이그레이션 단계를 적는다."""
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES (:step)"), {"step": step})


def test_startup_check_reads_the_migration_step(tmp_path, monkeypatch):
    monkeypatch.setattr(check_encryption, "APP_ENV", "dev")
    engines = {}
    for name, step in (("before", "d0e1f2a3b4c5"), ("head", "e1f2a3b4c5d6"), ("later", "f0e9d8c7b6a5")):
        engine = engines[name] = make_db(tmp_path, f"{name}.db")
        mark_step(engine, step)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)"
                )
            )
    before, head, later = (startup_error(engines[name]) for name in ("before", "head", "later"))
    assert "마이그레이션 전" in before
    assert "alembic upgrade head" in before
    assert f"대상 DB: {tmp_path / 'before.db'}" in before
    assert "마이그레이션 전" not in head
    assert "마이그레이션은 끝났는데" in head
    assert "alembic downgrade d0e1f2a3b4c5" in head
    assert "downgrade" not in later
    assert "f0e9d8c7b6a5" in later
    assert "app.check_encryption" in later
    for message in (before, head, later):
        commands = [line for line in message.splitlines() if line.startswith("    ")]
        assert commands
        assert all(
            line.startswith("    " + ".\\.venv\\Scripts\\python.exe -m ") and "(" not in line and "→" not in line
            for line in commands
        )
    assert all("Ctrl+C로 끄고 다시 켜세요" in message for message in (before, head))

    monkeypatch.setattr(check_encryption, "APP_ENV", "demo")
    demo = startup_error(engines["before"])
    assert (
        "    cd /opt/ieumnote/backend && runuser -u ieumnote -- env HOME=/var/lib/ieumnote .venv/bin/python -m alembic upgrade head"
        in demo.splitlines()
    )
    assert "Ctrl+C" not in demo
    for engine in engines.values():
        engine.dispose()


def test_startup_check_asks_for_the_missing_migration(tmp_path, monkeypatch):
    monkeypatch.setattr(check_encryption, "APP_ENV", "dev")
    head, known = check_encryption.migration_head()
    assert head == "a1b2c3d4e5f6"
    assert "e1f2a3b4c5d6" in known
    assert "f2a3b4c5d6e7" in known
    assert "b5c6d7e8f9a0" in known
    for name, step, said in (
        ("old", "e1f2a3b4c5d6", "마이그레이션 단계(e1f2a3b4c5d6)가 지금 코드(a1b2c3d4e5f6)보다 낮습니다"),
        ("now", head, None),
        ("newer", "f0e9d8c7b6a5", "모르는 마이그레이션 단계(f0e9d8c7b6a5)"),
    ):
        engine = make_db(tmp_path, f"{name}.db")
        mark_step(engine, step)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@b.kr', 'x', 'n', 'counselor')"
                )
            )
            connection.execute(
                text("INSERT INTO memos (counselor_id, content) VALUES (1, :c)"),
                {"c": crypto.encrypt(b"x", "memos.content")},
            )
        message = startup_error(engine)
        if said is None:
            assert message is None
        else:
            assert said in message and f"대상 DB: {tmp_path / (name + '.db')}" in message, message
            assert ("alembic upgrade head" in message) == (name == "old")
        engine.dispose()


def test_key_message_puts_restart_before_reset(tmp_path, monkeypatch):
    monkeypatch.setattr(check_encryption, "APP_ENV", "dev")
    wrong = make_db(tmp_path, "wrong-dev.db")
    with wrong.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO counselors (id, email, password_hash, name, role) VALUES (1, 'a@b.kr', 'x', 'n', 'counselor')"
            )
        )
        connection.execute(
            text("INSERT INTO memos (counselor_id, content) VALUES (1, :c)"),
            {"c": other_key_token(b"x", "memos.content")},
        )
    message = startup_error(wrong)
    assert "DATA_KEY가 이 DB의 키가 아닙니다" in message
    assert message.index("Ctrl+C") < message.index("app.seed")
    wrong.dispose()


def test_steps_before_encryption_match_the_migration_history():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    script = ScriptDirectory.from_config(config)
    below = {step.revision for step in script.iterate_revisions(check_encryption.BEFORE_ENCRYPTION, "base")}
    assert below == check_encryption.BEFORE_ENCRYPTION_STEPS
    assert script.get_revision(check_encryption.ENCRYPTION_STEP).down_revision == check_encryption.BEFORE_ENCRYPTION


def test_server_does_not_start_on_a_db_before_encryption(tmp_path, monkeypatch):
    engine = make_db(tmp_path, "before.db")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO students (name, school_year, grade, class_no, number, suicide_risk) VALUES ('가', 2026, 1, 1, 1, 0)"
            )
        )
    monkeypatch.setattr(main, "engine", engine)
    with pytest.raises(RuntimeError, match="마이그레이션 전"):
        with TestClient(main.app):
            pass
    engine.dispose()


def test_one_unreadable_value_gives_a_plain_message_and_home_still_opens(client, login_as, tmp_path, caplog):
    headers = login_as("test@school.kr")
    with sqlite3.connect(tmp_path / "test.db") as con:
        con.execute("UPDATE session_notes SET content = ? WHERE id = 1", (SECRET,))
        con.execute("UPDATE cases SET summary = ? WHERE id = 2", (SECRET,))
        con.execute("UPDATE students SET concern_group = ?, counselor_id = NULL WHERE name = '문소율'", (SECRET,))
    assert client.get("/api/dashboard", headers=headers).status_code == 200
    assert client.get("/api/students", headers=headers).status_code == 200
    roster = client.get("/api/students/roster", headers=headers)
    assert roster.status_code == 200
    assert any(row["name"] == "문소율" for row in roster.json())
    with caplog.at_level("ERROR", logger="uvicorn.error"):
        response = client.get("/api/cases/1", headers=headers)
    assert response.status_code == 500
    assert response.json() == {"detail": "저장된 기록 일부를 열 수 없습니다. 이음노트 담당자에게 알려 주세요."}
    assert "session_notes.content" in caplog.text
    assert "/api/cases/1" in caplog.text
    assert "SECRET" not in caplog.text
    with sqlite3.connect(tmp_path / "test.db") as con:
        con.execute("UPDATE cases SET risk_level = ? WHERE id = 2", (other_key_token(b'"none"', "cases.risk_level"),))
    response = client.get("/api/dashboard", headers=headers)
    assert response.status_code == 500
    assert response.json()["detail"].startswith("저장된 기록 일부를 열 수 없습니다")


def test_diagnostics_lists_row_numbers_without_values(client, tmp_path, monkeypatch, capsys):
    path = tmp_path / "test.db"
    with sqlite3.connect(path) as con:
        con.execute("UPDATE cases SET summary = ? WHERE id = 2", (SECRET,))
        con.execute(
            "UPDATE session_notes SET content = ? WHERE id = 3",
            (other_key_token(SECRET.encode("utf-8"), "session_notes.content"),),
        )
        con.execute("UPDATE students SET concern_group = NULL WHERE id = 4")
    engine = make_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        report = {row["column"]: row for row in check_encryption.scan(connection)}
    assert (report["cases.summary"]["plain"], report["cases.summary"]["bad_ids"]) == (1, [2])
    assert (
        report["session_notes.content"]["unreadable"],
        report["session_notes.content"]["ok"],
        report["session_notes.content"]["bad_ids"],
    ) == (1, 2, [3])
    assert (report["students.concern_group"]["null"], report["students.concern_group"]["bad_ids"]) == (1, [4])
    assert report["students.suicide_risk"]["bad_ids"] == []
    assert report["students.suicide_risk"]["ok"] == 6

    monkeypatch.setattr(check_encryption, "engine", engine)
    assert check_encryption.main() == 1
    out = capsys.readouterr().out
    assert "cases.summary: 문제 줄 id 2" in out
    assert "session_notes.content: 문제 줄 id 3" in out
    assert "SECRET" not in out
    assert "학생이" not in out
    engine.dispose()
    # 출력을 파일로 저장해도(cp949) 오류가 나지 않아야 한다
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}", "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp949"}
    saved = subprocess.run([sys.executable, "-m", "app.check_encryption"], cwd=BACKEND, env=env, capture_output=True)
    assert saved.returncode == 1
    assert b"Error" not in saved.stderr
    assert "cases.summary: 문제 줄 id 2" in saved.stdout.decode("cp949")
