"""복원 명령(app/restore.py)."""

import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import types
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app import audit_report, main, restore
from app.check_encryption import encrypted_columns, startup_check
from app.core import backup_format, backups, crypto, restore_changes, restore_mark, restores, server_lock
from app.core.clock import now_kst
from app.core.security import create_access_token
from app.database import Base, get_db, make_engine
from app.models import (
    Assessment,
    AssessmentRun,
    AuditLog,
    Case,
    Counselor,
    ExternalResult,
    Memo,
    RiskAlert,
    ScheduleItem,
    SchoolSeal,
    SessionNote,
    Student,
    StudentEnrollment,
)

BACKEND = Path(__file__).resolve().parents[1]
HEAD = restores.code_head()[0]
PLAIN_STEP = "d0e1f2a3b4c5"
SECRET = "SECRET-7f3a"
TYPES = {f"{table}.{column}": column_type for table, column, column_type in encrypted_columns()}
T0 = datetime(2026, 10, 1, 9)


def raw(path: Path, sql: str, *params) -> list:
    with closing(sqlite3.connect(path)) as con, con:
        return con.execute(sql, params).fetchall()


def stamp(path: Path, step: str = HEAD) -> None:
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        con.execute("DELETE FROM alembic_version")
        con.execute("INSERT INTO alembic_version VALUES (?)", (step,))


@contextmanager
def edit(path: Path):
    """백업한 뒤에 기록을 고친다."""
    engine = make_engine(f"sqlite:///{path}")
    with Session(engine) as session:
        yield session
        session.commit()
    engine.dispose()


def build(path: Path) -> None:
    """상담사 둘, 학생 둘과 케이스, 일지, 검사, 알림, 메모, 접속기록이 있는 DB."""
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()
    stamp(path)
    with edit(path) as session:
        me = Counselor(email="me@school.kr", name="담당상담사", password_hash="hash-1", created_at=T0)
        you = Counselor(email="you@school.kr", name="다른상담사", password_hash="hash-2", created_at=T0)
        session.add_all([me, you, Assessment(id="phq_a", name="PHQ-A", definition={}, version="1")])
        session.flush()
        haru = Student(
            name="강하루",
            school_year=2026,
            grade=2,
            class_no=1,
            number=7,
            counselor_id=me.id,
            concern_group="general",
            created_at=T0,
        )
        dam = Student(name="서도담", school_year=2026, grade=3, class_no=2, number=12, created_at=T0)
        session.add_all([haru, dam])
        session.flush()
        case = Case(student_id=haru.id, risk_level="watch", status="open", opened_at=T0)
        session.add(case)
        session.flush()
        session.add_all(
            [
                SessionNote(
                    case_id=case.id,
                    counselor_id=me.id,
                    held_at=datetime(2026, 10, 2, 10),
                    content=f"첫 상담 {SECRET}",
                    created_at=T0,
                ),
                SessionNote(
                    case_id=case.id,
                    counselor_id=me.id,
                    held_at=datetime(2026, 10, 9, 10),
                    content=f"둘째 상담 {SECRET}",
                    created_at=T0,
                ),
            ]
        )
        run = AssessmentRun(
            student_id=haru.id,
            assessment_id="phq_a",
            mode="paper",
            started_at=datetime(2026, 10, 2, 11),
            finished_at=datetime(2026, 10, 2, 11, 10),
        )
        session.add(run)
        session.flush()
        session.add_all(
            [
                RiskAlert(
                    student_id=haru.id,
                    run_id=run.id,
                    item_no=9,
                    source="assessment_item",
                    detail=f"PHQ-A 9번 {SECRET}",
                    created_at=datetime(2026, 10, 2, 11, 10),
                ),
                Memo(counselor_id=me.id, content=f"보호자 연락 {SECRET}", created_at=T0),
                AuditLog(counselor_id=me.id, action="view_case", target_type="case", target_id=case.id, created_at=T0),
            ]
        )


def business(path: Path) -> dict:
    """접속기록과 메모를 뺀 모든 테이블의 값."""
    tables = [
        name
        for (name,) in raw(
            path,
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN ('audit_logs', 'sqlite_sequence', 'memos') ORDER BY name",
        )
    ]
    return {table: raw(path, f"SELECT * FROM {table} ORDER BY rowid") for table in tables}


def sealed(source: Path, out: Path, **meta) -> Path:
    """DB 파일을 백업 형식으로 만든다. 메타데이터를 고칠 수 있다."""
    data = source.read_bytes()
    out.write_bytes(
        backup_format.seal(
            data,
            {
                "made": now_kst().isoformat(),
                "db": "school.db",
                "step": HEAD,
                "kind": "manual",
                "bytes": len(data),
                **meta,
            },
        )
    )
    return out


def pre_restore_files(path: Path) -> list[Path]:
    return sorted((path.parent / "backups").glob("이음노트-복구전-*.inbak"))


def opened(path: Path) -> tuple[dict, sqlite3.Connection]:
    meta, data = backup_format.open_sealed(path.read_bytes())
    memory = sqlite3.connect(":memory:")
    memory.deserialize(data)
    return meta, memory


def leftovers(path: Path) -> list[str]:
    """DB 폴더에 남은 임시 파일과 평문 DB."""
    return sorted(
        item.name for item in path.parent.iterdir() if "복구중" in item.name or (item.suffix == ".db" and item != path)
    )


def run(capsys, *args, db_file: Path) -> tuple[int, str]:
    """명령을 실행한다. (종료 코드, 출력)"""
    code = restore.main([str(arg) for arg in args], db_file=db_file)
    out = capsys.readouterr().out
    out.encode("cp949")
    return code, out


def confirmed(capsys, db_file: Path, backup: Path) -> str:
    """미리 보기에 나온 확인 코드."""
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0, out
    return re.findall(r"--yes ([A-Z2-7]{4})", out)[-1]


def memo_texts(path: Path, counselor: int | None = None) -> list[str]:
    """메모의 내용. counselor를 주면 그 상담사의 것만."""
    rows = raw(path, "SELECT counselor_id, content FROM memos ORDER BY id")
    return [TYPES["memos.content"].process_result_value(value, None) for who, value in rows if counselor in (None, who)]


@contextmanager
def served(db_file: Path, monkeypatch):
    """그 DB로 실행한 서버."""
    engine = make_engine(f"sqlite:///{db_file}")
    monkeypatch.setattr(main, "engine", engine)
    sessions = sessionmaker(bind=engine)

    def db():
        with sessions() as session:
            yield session

    main.app.dependency_overrides[get_db] = db
    try:
        with TestClient(main.app) as client:
            yield client
    finally:
        main.app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def restore_yes(capsys, db_file: Path, backup: Path) -> tuple[int, str]:
    """미리 보기에 나온 확인 코드로 복원한다."""
    return run(capsys, backup, "--yes", confirmed(capsys, db_file, backup), db_file=db_file)


def index_damaged(path: Path, duplicate: bool = False) -> None:
    """색인만 손상된 DB. 유니크 인덱스를 스키마에서 감추고 줄을 넣은 뒤 되돌린다."""
    with closing(sqlite3.connect(path)) as con:
        row = con.execute(
            "SELECT type, name, tbl_name, rootpage, sql FROM sqlite_schema WHERE name = 'uq_cases_one_active_per_student'"
        ).fetchone()
        con.execute("PRAGMA writable_schema=ON")
        con.execute("DELETE FROM sqlite_schema WHERE name = 'uq_cases_one_active_per_student'")
        con.commit()
    with closing(sqlite3.connect(path)) as con:
        student = 1 if duplicate else 2
        token = raw(path, "SELECT risk_level FROM cases WHERE id = 1")[0][0]
        con.execute(
            "INSERT INTO cases (student_id, opened_at, status, risk_level) VALUES (?, '2026-10-30 09:30:00', 'open', ?)",
            (student, token),
        )
        con.commit()
        con.execute("PRAGMA writable_schema=ON")
        con.execute("INSERT INTO sqlite_schema (type, name, tbl_name, rootpage, sql) VALUES (?, ?, ?, ?, ?)", row)
        con.commit()
    with pytest.raises(backups.BackupError) as error:
        backups.snapshot(path)
    assert error.value.kind == "db_check"


def page_damaged(path: Path, table: str = "session_notes") -> None:
    """테이블 하나의 페이지를 0xFF로 덮어 읽을 수 없게 한다."""
    [(root,)] = raw(path, "SELECT rootpage FROM sqlite_master WHERE name = ?", table)
    data = bytearray(path.read_bytes())
    data[(root - 1) * 4096 : root * 4096] = b"\xff" * 4096
    path.write_bytes(bytes(data))
    with pytest.raises(backups.BackupError) as error:
        backups.snapshot(path)
    assert error.value.kind in ("db_check", "unreadable")


@pytest.fixture
def made(tmp_path):
    """(DB 파일, 백업, 백업할 때의 값)"""
    db_file = tmp_path / "school.db"
    build(db_file)
    backup = backups.run(db_file, "manual")
    return db_file, backup, business(db_file)


@pytest.fixture(scope="session")
def old_db(tmp_path_factory) -> Path:
    """칸을 암호화하기 전 단계의 DB."""
    path = tmp_path_factory.mktemp("old") / "school.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}", "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", PLAIN_STEP],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert done.returncode == 0, done.stderr[-2000:]
    with closing(sqlite3.connect(path)) as con, con:
        con.execute(
            "INSERT INTO students (name, school_year, grade, class_no, number, concern_group, suicide_risk) VALUES ('옛학생', 2026, 1, 1, 3, 'priority', 0)"
        )
    return path


def old_backup(old_db: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "src" / "school.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(old_db.read_bytes())
    return sealed(copy, tmp_path / "old.inbak", step=PLAIN_STEP)


def test_list_shows_backups_newest_first(made, capsys):
    db_file, backup, before = made
    folder = db_file.parent / "backups"
    other = folder / "이음노트-백업-school-20261001-090000.inbak"
    blob = backup_format.seal(b"x" * 40, {"kind": "auto"})
    other.write_bytes(blob[:10] + bytes(8) + blob[18:])
    (folder / "이음노트-복구전-school-20261002-090000.inbak").write_bytes(
        backup_format.seal(b"x" * 40, {"kind": "pre-restore"})
    )
    (folder / "이음노트-복구전-school-20261003-090000.inbak").write_bytes(
        backup_format.seal(b"x" * 40, {"kind": restores.RAW_KIND})
    )
    code, out = run(capsys, db_file=db_file)
    lines = [line for line in out.splitlines() if line.startswith("  ")]
    assert code == 0
    assert f'"{backup}"' in lines[0]
    assert "수동" in lines[0]
    assert "상한 DB 보관(복구에 쓰지 않음)" in lines[1]
    assert "복구 전" in lines[2]
    assert "다른 키(이 키로 열 수 없음)" in lines[3]
    assert f'app.restore "{backup}"' in out
    assert business(db_file) == before
    assert out.splitlines()[1] == "지금 DB: 이상 없음"
    assert "복구 전 보관 파일 2개(가장 오래된 것 2026-10-02, " in out
    assert "앱이 지우지 않습니다" in out


def test_list_when_the_usb_is_missing(made, monkeypatch, capsys):
    db_file, _backup, _ = made
    monkeypatch.setattr(backups, "BACKUP_DIR", str(db_file.parent / "없는USB" / "이음노트백업"))
    code, out = run(capsys, db_file=db_file)
    assert code == 1
    assert "백업 폴더가 보이지 않습니다" in out
    assert "없는USB" in out
    assert "USB를 꽂고 같은 명령을 다시 하세요" in out
    assert "$env:BACKUP_DIR=" in out
    assert "지금 백업" not in out
    assert "담당자에게" not in out


def test_drive_hint_uses_the_real_folder():
    hint = restores._drive_hint(Path("E:/상담실 백업/이음노트"))
    assert "(예: E: → F:)" in hint
    assert "$env:BACKUP_DIR='F:\\상담실 백업\\이음노트'" in hint
    assert "(예: F: → G:)" in restores._drive_hint(Path("F:/이음노트백업"))


def test_wrong_usage(capsys, tmp_path):
    for args in (["--yes"], ["a", "b"], ["a.inbak", "--yes"], ["a.inbak", "--yes", "--reindex"]):
        assert restore.main(args, db_file=tmp_path / "x.db") == 2, args
    out = capsys.readouterr().out
    out.encode("cp949")
    assert "쓰는 법" in out
    assert "<확인>" in out
    assert "--reindex" in out


def test_restore_refuses_root(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(restore, "running_as_root", lambda: True)
    assert restore.main([], db_file=tmp_path / "x.db") == 1
    assert "root로는 돌리지 않습니다" in capsys.readouterr().out


def test_preview_changes_nothing_but_one_audit_row(made, monkeypatch, capsys):
    db_file, backup, _ = made
    monkeypatch.setenv("SSH_CONNECTION", "192.168.0.5 51234 10.0.0.2 22")
    with edit(db_file) as session:
        session.add(Memo(counselor_id=1, content="백업 뒤 메모", created_at=datetime(2026, 10, 30, 8)))
    after, memos = business(db_file), raw(db_file, "SELECT * FROM memos")
    rows = len(raw(db_file, "SELECT id FROM audit_logs"))
    lock = server_lock.hold(db_file)
    try:
        code, out = run(capsys, backup, db_file=db_file)
    finally:
        server_lock.release(lock)
    assert code == 0
    assert "미리 보기만 했습니다(지금 DB는 그대로)" in out
    assert re.search(rf'app\.restore "{re.escape(str(backup))}" --yes [A-Z2-7]{{4}}', out)
    assert business(db_file) == after
    assert raw(db_file, "SELECT * FROM memos") == memos
    assert len(raw(db_file, "SELECT id FROM audit_logs")) == rows + 1
    assert raw(
        db_file, "SELECT counselor_id, target_type, ip, detail FROM audit_logs WHERE action = 'restore_check'"
    ) == [(None, "db", "192.168.0.5", f"명령, {restore._user()}, {backup.name}, 미리 보기")]
    assert not pre_restore_files(db_file)
    assert leftovers(db_file) == []


def test_nothing_changes_says_so(made, capsys):
    db_file, backup, _ = made
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "4 복구하면 바뀌는 것: 없음" in out
    assert "먼저 볼 학생" not in out
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE assessments SET version = '2' WHERE id = 'phq_a'")
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "학생과 상관없는 것: 검사 목록 바뀜" in out
    assert "없음(" not in out


def test_seal_change_is_reported_by_name(made, capsys):
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(
            SchoolSeal(
                id=1,
                content_type="image/png",
                size=4,
                data=b"seal",
                uploaded_by=1,
                uploaded_at=datetime(2026, 10, 30, 9),
            )
        )
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "학생과 상관없는 것: 직인 그림 바뀜" in out
    assert "school_seals" not in out
    assert "없음(" not in out


def many(path: Path) -> dict:
    """규칙마다 바뀐 학생을 한 명씩 만든다(1학년, 번호는 규칙의 순서)."""
    ids = {}
    with edit(path) as session:
        me, you = session.query(Counselor).order_by(Counselor.id).all()
        for number in range(2, 19):
            owner = None if number in (3, 18) else (you.id if number == 4 else me.id)
            student = Student(
                name=f"학생{number:02d}",
                school_year=2026,
                grade=1,
                class_no=5,
                number=number,
                counselor_id=owner,
                concern_group="general" if number == 2 else None,
                created_at=T0,
            )
            session.add(student)
            session.flush()
            ids[number] = student.id
        for number in (7, 8, 12, 13, 14):
            session.add(Case(id=100 + number, student_id=ids[number], risk_level="watch", status="open", opened_at=T0))
        session.flush()
        for number in (13, 14):
            session.add(
                SessionNote(
                    id=100 + number,
                    case_id=100 + number,
                    counselor_id=me.id,
                    held_at=T0,
                    content=f"상담 {SECRET}",
                    created_at=T0,
                )
            )
        session.add(AssessmentRun(id=111, student_id=ids[11], assessment_id="phq_a", mode="paper", started_at=T0))
        session.add(
            ScheduleItem(
                id=116,
                counselor_id=me.id,
                student_id=ids[16],
                kind="student",
                starts_at=datetime(2026, 11, 2, 10),
                created_at=T0,
            )
        )
        session.add(Memo(id=50, counselor_id=me.id, content=f"지울 메모 {SECRET}", created_at=T0))
    return ids


def test_preview_lists_what_each_student_loses(made, capsys):
    db_file, _backup, _ = made
    ids = many(db_file)
    backup = backups.run(db_file, "manual")
    today = now_kst().replace(microsecond=0)
    with edit(db_file) as session:
        me, you = session.query(Counselor).order_by(Counselor.id).all()
        get = lambda number: session.get(Student, ids[number])  # noqa: E731
        session.add(
            Student(
                name="학생01", school_year=2026, grade=1, class_no=5, number=1, counselor_id=me.id, created_at=today
            )
        )
        get(2).concern_group = "priority"
        get(3).counselor_id = me.id
        get(4).counselor_id = me.id
        get(5).suicide_risk = True
        session.add(
            Case(
                id=206,
                student_id=ids[6],
                risk_level="crisis",
                status="open",
                opened_at=datetime(2026, 10, 30, 9),
                summary=f"요약 {SECRET}",
            )
        )
        session.get(Case, 107).risk_level = "crisis"
        session.get(Case, 108).status, session.get(Case, 108).closed_at = "closed", datetime(2026, 10, 30, 10)
        session.add(
            RiskAlert(
                student_id=ids[9],
                item_no=9,
                source="assessment_item",
                detail=f"9번 {SECRET}",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
        session.add(AssessmentRun(id=210, student_id=ids[10], assessment_id="phq_a", mode="paper", started_at=today))
        session.get(AssessmentRun, 111).finished_at = datetime(2026, 10, 30, 11)
        session.add(
            SessionNote(
                id=212,
                case_id=112,
                counselor_id=me.id,
                held_at=datetime(2026, 10, 30, 13),
                content=f"새 상담 {SECRET}",
                created_at=today,
            )
        )
        session.get(SessionNote, 113).content = f"고친 상담 {SECRET}"
        session.get(SessionNote, 114).discarded_at = datetime(2026, 10, 30, 14)
        session.add(
            ScheduleItem(
                id=215,
                counselor_id=me.id,
                student_id=ids[15],
                kind="student",
                starts_at=datetime(2026, 10, 31, 14),
                note=f"메모 {SECRET}",
                created_at=today,
            )
        )
        session.get(ScheduleItem, 116).status = "cancelled"
        session.add(
            ExternalResult(
                student_id=ids[17],
                test_name="MMPI-A",
                administered_at=datetime(2026, 10, 29),
                summary=f"요약 {SECRET}",
                recorded_by=me.id,
                created_at=today,
            )
        )
        session.add(
            RiskAlert(
                student_id=ids[18],
                item_no=9,
                source="crisis_item_skipped",
                detail="담당 없는 학생",
                created_at=datetime(2026, 10, 30, 10, 30),
            )
        )
        session.add(
            ScheduleItem(
                counselor_id=me.id,
                kind="admin",
                title=f"회의 {SECRET}",
                starts_at=datetime(2026, 10, 31, 15),
                created_at=today,
            )
        )
        session.delete(session.get(Memo, 50))
        me.password_hash = "hash-9"
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=today)
        session.add(newcomer)
    with edit(db_file) as session:
        session.add(Memo(id=50, counselor_id=1, content=f"다른 메모 {SECRET}", created_at=datetime(2026, 10, 30, 8)))
    code, out = run(capsys, backup, db_file=db_file)
    lines = out.splitlines()
    assert code == 0
    assert SECRET not in out

    def line(number: int) -> str:
        return next(text for text in lines if f"1-5-{number:02d} 학생{number:02d}:" in text)

    expected = {
        1: "새로 등록(복구하면 명단에서 빠짐)",
        2: "관심군 우선관리군 → 일반관리군",
        3: "담당 풀림",
        4: "담당 → 다른상담사",
        5: "자살위험 표시 사라짐",
        6: "케이스 접수(위험도 위기)",
        7: "위험도 위기 → 관찰",
        8: "케이스 종결 → 진행 중",
        9: "위기 응답 알림 1(10-30 10:12)",
        10: "검사 1",
        11: "제출이 풀리는 검사 1",
        12: "일지 1(10-30)",
        13: "고친 일지 1 → 고치기 전으로",
        14: "지운 일지 1 되살아남",
        15: "일정 10-31 14:00",
        16: "일정 1건 취소 → 예정",
        17: "외부 결과 1",
        18: "확인 권장 알림 1(10-30 10:30)",
    }
    for number, item in expected.items():
        assert item in line(number), (number, line(number))
    mine, none = lines.index("  담당상담사 <me@school.kr>"), lines.index("  담당 없음")
    assert mine < lines.index(line(4)) < none < lines.index(line(18))
    assert lines.index(line(3)) < lines.index(line(1))
    assert (
        lines.index(next(text for text in lines if text.startswith("  오늘 시작해 제출 전인 검사: 1-5-10 학생10")))
        < mine
    )
    other = next(text for text in lines if "학생과 상관없는 것" in text).split(": ", 1)[1].split(", ")
    assert set(other) == {
        "학생 없는 일정 1",
        "지운 메모 다시 나타남 1",
        "새 계정 new@school.kr",
        "비밀번호가 백업 때 것으로 돌아가는 계정 me@school.kr",
    }
    summary = next(text for text in lines if text.startswith("  먼저 볼 학생"))
    assert lines[lines.index(summary) + 1].startswith("  접속기록")
    for number in (2, 3, 4, 5, 6, 7, 9, 18):
        assert f"1-5-{number:02d} 학생{number:02d}" in summary, number


def test_long_lists_fold_new_students_and_end_with_a_summary(made, capsys):
    db_file, backup, _ = made
    with edit(db_file) as session:
        for number in range(1, 8):
            session.add(
                Student(
                    name=f"새학생{number}",
                    school_year=2026,
                    grade=1,
                    class_no=9,
                    number=number,
                    created_at=datetime(2026, 10, 30, 9),
                    suicide_risk=number == 2,
                    concern_group="priority" if number == 3 else None,
                )
            )
        session.get(Student, 1).suicide_risk = True
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "새로 등록한 학생 5명(다른 기록 없음): 복구하면 명단에서 빠짐" in out
    assert "1-9-01 새학생1" not in out
    assert "1-9-02 새학생2: 새로 등록(복구하면 명단에서 빠짐), 자살위험 표시(백업 뒤 넣음)" in out
    assert "1-9-03 새학생3: 새로 등록(복구하면 명단에서 빠짐), 우선관리군(백업 뒤 넣음)" in out
    assert (
        "  먼저 볼 학생 3명(알림, 위험 표시, 담당, 일정 시각, 동의, 자리, 학적): 1-9-02 새학생2, 1-9-03 새학생3, 2-1-07 강하루"
        in out
    )


def test_every_column_change_is_listed(made, capsys):
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(
            Student(id=3, name="한이든", school_year=2026, grade=1, class_no=1, number=1, counselor_id=1, created_at=T0)
        )
        session.add(
            ScheduleItem(
                id=30, counselor_id=1, student_id=3, kind="student", starts_at=datetime(2026, 11, 5, 10), created_at=T0
            )
        )
        session.get(SessionNote, 2).discarded_at = datetime(2026, 10, 3)
        session.add(
            AssessmentRun(
                id=40,
                student_id=1,
                assessment_id="phq_a",
                mode="onscreen",
                started_at=datetime(2026, 10, 2, 9),
                responses=[],
            )
        )
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.get(ScheduleItem, 30).starts_at = datetime(2026, 11, 4, 14)
        haru = session.get(Student, 1)
        haru.class_no, haru.name = 4, "강하루나"
        dam = session.get(Student, 2)
        dam.consent_at, dam.consent_by = date(2026, 10, 30), "guardian"
        session.get(Case, 1).status = "monitoring"
        session.get(SessionNote, 1).held_at = datetime(2026, 10, 2, 11)
        session.get(SessionNote, 2).discarded_at = None
        session.get(AssessmentRun, 40).responses = [{"no": 1, "value": 2}]
    code, out = run(capsys, backup, db_file=db_file)
    line = next(text for text in out.splitlines() if "2-4-07 강하루나:" in text)
    for item in (
        "자리 2026학년도 2-4-07 → 2026학년도 2-1-07",
        "이름, 생년월일 → 고치기 전으로",
        "케이스 모니터링 → 진행 중",
        "고친 일지 1 → 고치기 전으로",
        "되살린 일지 1 → 다시 지움",
        "검사 응답 → 백업 때로 1",
    ):
        assert item in line, (item, line)
    assert "    3-2-12 서도담: 상담 동의 → 기록 없음" in out.splitlines()
    assert "    1-1-01 한이든: 일정 시각 11-04 14:00 → 11-05 10:00" in out.splitlines()
    # 자리와 동의, 일정 시각은 그것만 바뀌어도 요약에 나온다
    assert code == 0
    assert (
        "먼저 볼 학생 3명(알림, 위험 표시, 담당, 일정 시각, 동의, 자리, 학적): 1-1-01 한이든, 2-4-07 강하루나, 3-2-12 서도담"
        in out
    )
    assert "없음(" not in out


def test_seat_of_the_day_is_not_a_hand_edit(made, capsys):
    db_file, backup, _ = made
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE session_notes SET school_year = 2026, grade = 2, class_no = 4 WHERE id = 1")
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "4 복구하면 바뀌는 것: 없음" in out
    assert "고친 일지" not in out


def test_enrollment_lines_follow_the_student_lines(made, capsys):
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(
            Student(
                name="새학생", school_year=2026, grade=1, class_no=9, number=1, created_at=datetime(2026, 10, 30, 9)
            )
        )
        session.query(Student).filter_by(name="강하루").one().number = 30
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "새로 등록" in out
    assert "자리 " in out
    assert "학적 이력" not in out
    assert "student_enrollments" not in out

    with edit(db_file) as session:
        dam = session.query(Student).filter_by(name="서도담").one()
        line = session.query(StudentEnrollment).filter_by(student_id=dam.id).one()
        line.status, line.ended_on = "transferred", date(2026, 10, 30)
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "3-2-12 서도담: 학적 전출 → 재학" in out
    assert "학적 이력" not in out
    assert any(text.startswith("  먼저 볼 학생") and "3-2-12 서도담" in text for text in out.splitlines())

    with edit(db_file) as session:
        dam = session.query(Student).filter_by(name="서도담").one()
        session.query(StudentEnrollment).filter_by(student_id=dam.id).one().status = "enrolled"
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "3-2-12 서도담: 학적의 날짜 → 고치기 전으로" in out
    assert "학적 전출" not in out


def test_preview_of_an_old_step_backup_leaves_no_plain_copy(made, old_db, tmp_path, capsys):
    db_file, _backup, before = made
    code, out = run(capsys, old_backup(old_db, tmp_path), db_file=db_file)
    assert code == 0
    assert f"{PLAIN_STEP} → {HEAD}" in out
    assert leftovers(db_file) == []
    assert business(db_file) == before


def test_restore_puts_the_backup_back_in_place(made, capsys):
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(
            SessionNote(
                case_id=1,
                counselor_id=1,
                held_at=datetime(2026, 10, 30, 10),
                content=f"백업 뒤 {SECRET}",
                created_at=datetime(2026, 10, 30, 10),
            )
        )
    inode = os.stat(db_file).st_ino
    idle = sqlite3.connect(db_file)
    try:
        assert idle.execute("SELECT count(*) FROM session_notes").fetchone() == (3,)
        code, out = restore_yes(capsys, db_file, backup)
        assert code == 0, out
        assert idle.execute("SELECT count(*) FROM session_notes").fetchone() == (2,)
    finally:
        idle.close()
    assert os.stat(db_file).st_ino == inode
    assert business(db_file) == before
    assert raw(db_file, "PRAGMA integrity_check") == [("ok",)]
    engine = make_engine(f"sqlite:///{db_file}")
    with engine.connect() as connection:
        startup_check(connection)
    engine.dispose()
    [pre] = pre_restore_files(db_file)
    meta, memory = opened(pre)
    contents = [
        TYPES["session_notes.content"].process_result_value(value, None)
        for (value,) in memory.execute("SELECT content FROM session_notes")
    ]
    memory.close()
    assert meta["kind"] == "pre-restore"
    assert f"백업 뒤 {SECRET}" in contents
    [(detail,)] = raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_db'")
    assert detail.startswith(f"명령, {restore._user()}, {backup.name}, 접속기록 ")
    assert detail.endswith(f"복구 전: {pre.name}")
    assert "복구했습니다. 이어서:" in out
    assert "헤더에 '처음 화면으로'" in out
    assert "종료는 선생님만 할 수 있어요" in out
    assert f'app.restore "{pre}"' in out
    assert f'"{pre}" --yes' not in out
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)
    assert server_lock.lock_file(db_file).exists()
    assert leftovers(db_file) == []


def test_screen_opened_before_the_restore_cannot_save(made, capsys, monkeypatch):
    db_file, backup, _ = made
    auth = {"Authorization": f"Bearer {create_access_token(1)}"}
    note = {"held_at": "2026-10-30T15:00:00", "content": "복구 전 화면에서 쓴 일지"}
    with served(db_file, monkeypatch) as client:
        before = client.get("/api/auth/me", headers=auth).headers[restore_mark.HEADER]
    assert before == restore_mark.NEVER
    with edit(db_file) as session:
        session.get(Student, 2).counselor_id = 1
        session.add(Case(student_id=2, risk_level="watch", status="open", opened_at=datetime(2026, 10, 30, 10)))
    assert restore_yes(capsys, db_file, backup)[0] == 0
    with edit(db_file) as session:
        session.get(Student, 2).counselor_id = 1
        session.add(Case(student_id=2, risk_level="crisis", status="open", opened_at=datetime(2026, 10, 30, 14)))
    assert raw(db_file, "SELECT id FROM cases WHERE student_id = 2") == [(2,)]
    [(restored,)] = raw(db_file, "SELECT max(created_at) FROM audit_logs WHERE action = 'restore_db'")
    with served(db_file, monkeypatch) as client:
        stale = client.post("/api/cases/2/notes", json=note, headers={**auth, restore_mark.HEADER: before})
        assert stale.status_code == 409
        assert "백업 시점으로 복원해" in stale.json()["detail"]
        assert stale.headers[restore_mark.HEADER] == restored
        relogin = {"Authorization": f"Bearer {create_access_token(1)}", restore_mark.HEADER: before}
        assert client.post("/api/cases/2/notes", json=note, headers=relogin).status_code == 409
        assert raw(db_file, "SELECT count(*) FROM session_notes WHERE case_id = 2") == [(0,)]
        assert client.get("/api/auth/me", headers=auth).headers[restore_mark.HEADER] == restored
        assert (
            client.post("/api/cases/2/notes", json=note, headers={**auth, restore_mark.HEADER: restored}).status_code
            == 201
        )
        assert client.get("/api/health", headers={restore_mark.HEADER: before}).status_code == 409


def test_confirmation_code_binds_the_preview(made, capsys):
    db_file, backup, before = made
    with edit(db_file) as session:
        session.get(SessionNote, 1).content = "고친 상담"
    old = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        session.get(SessionNote, 1).content = "한 번 더 고친 상담"
    code, out = run(capsys, backup, "--yes", old, db_file=db_file)
    assert code == 1
    assert "미리 보기 뒤에 새로 생기거나 바뀐 기록이 있거나" in out
    assert not re.search(r"--yes [A-Z2-7]{4}", out)
    again = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        session.delete(session.get(Memo, 1))
    code, out = run(capsys, backup, "--yes", again, db_file=db_file)
    assert code == 1
    assert "지운 메모 다시 나타남 1" in out
    with edit(db_file) as session:
        session.add(
            RiskAlert(
                student_id=2,
                item_no=9,
                source="assessment_item",
                detail="새 알림",
                created_at=datetime(2026, 10, 30, 13, 55),
            )
        )
    after = business(db_file)
    checks = raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_check' ORDER BY id")
    code, out = run(capsys, backup, "--yes", old, db_file=db_file)
    assert code == 1
    assert "3-2-12 서도담: 위기 응답 알림 1(10-30 13:55)" in out
    assert "미리 보기부터 다시" in out
    assert out.rstrip().splitlines()[-1].endswith(f'app.restore "{backup}"')
    assert not re.search(r"--yes [A-Z2-7]{4}", out)
    assert business(db_file) == after
    assert not pre_restore_files(db_file)
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_check' ORDER BY id") == checks + [
        (f"명령, {restore._user()}, {backup.name}, 확인 글자 다름",)
    ]
    new = confirmed(capsys, db_file, backup)
    assert new != old
    code, out = run(capsys, backup, "--yes", new.lower(), db_file=db_file)
    assert code == 0
    assert business(db_file) == before


def test_old_migration_step_is_brought_up_to_the_code(made, old_db, tmp_path, capsys):
    db_file, _backup, _ = made
    code, out = restore_yes(capsys, db_file, old_backup(old_db, tmp_path))
    assert code == 0
    assert f"2 마이그레이션 단계: {PLAIN_STEP} → {HEAD}" in out
    assert raw(db_file, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    [(token,)] = raw(db_file, "SELECT concern_group FROM students")
    assert token.startswith("enc:v1:")
    assert TYPES["students.concern_group"].process_result_value(token, None) == "priority"
    assert leftovers(db_file) == []


def test_migration_failure_leaves_no_plain_copy(made, old_db, tmp_path, monkeypatch, capsys):
    db_file, _backup, before = made
    backup = old_backup(old_db, tmp_path)
    monkeypatch.setattr(
        restores.subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess([], 1, "", "alembic: 일부러 실패"),
    )
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 1
    assert "백업의 마이그레이션 단계를 올리지 못했습니다. 지금 DB는 그대로입니다." in out
    assert "일부러 실패" in out
    assert leftovers(db_file) == []
    assert business(db_file) == before
    monkeypatch.undo()

    def broken(_path):
        raise RuntimeError("일부러")

    monkeypatch.setattr(restores, "read_db", broken)
    with pytest.raises(RuntimeError, match="일부러"):
        restore.main([str(backup)], db_file=db_file)
    capsys.readouterr()
    assert leftovers(db_file) == []
    assert business(db_file) == before


def test_leftover_journal_is_rolled_back_by_the_snapshot(made, capsys):
    db_file, backup, before = made
    with closing(sqlite3.connect(db_file)) as con, con:
        con.executemany(
            "INSERT INTO audit_logs (action, target_type, detail) VALUES ('view_case', 'case', ?)",
            [(f"줄 {n}" * 20,) for n in range(3000)],
        )
    code = (
        "import os, sqlite3, sys\n"
        "con = sqlite3.connect(sys.argv[1])\n"
        "con.execute('PRAGMA cache_size=1')\n"
        "con.execute('BEGIN')\n"
        "con.execute(\"UPDATE audit_logs SET detail = 'HOT'\")\n"
        "con.execute(\"UPDATE students SET name = 'HOT'\")\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", code, str(db_file)], check=True)
    journal = db_file.with_name(db_file.name + "-journal")
    assert journal.exists()
    exit_code, _out = restore_yes(capsys, db_file, backup)
    assert exit_code == 0
    assert business(db_file) == before
    assert not journal.exists()
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE detail = 'HOT'") == [(0,)]


def test_missing_db_is_made_again_and_a_lone_journal_is_sealed_first(made, capsys):
    db_file, backup, before = made
    hot = db_file.parent / "other" / "school.db"
    hot.parent.mkdir()
    hot.write_bytes(db_file.read_bytes())
    with closing(sqlite3.connect(hot)) as con, con:
        con.execute("UPDATE students SET name = '다른DB'")
    db_file.unlink()
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert "5 복구 전 백업: 없음" in out
    assert business(db_file) == before
    assert not pre_restore_files(db_file)
    if os.name != "nt":
        assert oct(db_file.stat().st_mode & 0o777) == "0o600"
    code = (
        "import os, sqlite3, sys\n"
        "con = sqlite3.connect(sys.argv[1])\n"
        "con.execute('PRAGMA cache_size=1')\n"
        "con.execute('BEGIN')\n"
        "con.execute(\"UPDATE students SET name = 'HOT'\")\n"
        "con.execute(\"UPDATE audit_logs SET detail = 'HOT'\")\n"
        "con.executemany('INSERT INTO audit_logs (action, target_type, detail) VALUES (?, ?, ?)', [('x', 'db', 'y' * 190)] * 2000)\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", code, str(hot)], check=True)
    journal = db_file.with_name(db_file.name + "-journal")
    hot.with_name("school.db-journal").replace(journal)
    hot.unlink()
    db_file.unlink()
    size = journal.stat().st_size
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0, out
    [evidence] = pre_restore_files(db_file)
    meta, _memory = opened(evidence)
    assert meta["kind"] == restores.RAW_KIND
    assert meta["parts"] == [[journal.name, size]]
    assert not journal.exists()
    assert business(db_file) == before
    assert raw(db_file, "PRAGMA integrity_check") == [("ok",)]


def test_empty_db_file_is_filled(made, capsys):
    db_file, backup, before = made
    db_file.write_bytes(b"")
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert "5 복구 전 백업: 없음" in out
    assert business(db_file) == before


def test_index_damaged_db_offers_a_reindex_and_keeps_an_undoable_copy(made, capsys, caplog):
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(
            RiskAlert(
                student_id=1,
                item_no=9,
                source="assessment_item",
                detail="위기",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
        session.add(
            AuditLog(
                counselor_id=1,
                action="view_case",
                target_type="case",
                target_id=1,
                detail="상한 날",
                created_at=datetime(2026, 10, 30, 10, 20),
            )
        )
    index_damaged(db_file)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        code, out = run(capsys, backup, db_file=db_file)
    assert "DB 검사에서 문제" not in caplog.text
    assert logging.getLogger("uvicorn.error").disabled is False
    assert code == 0
    assert "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in out
    assert "3-2-12 서도담: 케이스 접수" in out
    assert "지금 DB는 색인만 상했습니다" in out
    assert "색인 다시 만들기가 실패했을 때만 복구하세요" in out
    assert "되돌릴 수 없습니다" not in out
    assert out.rstrip().splitlines()[-1].endswith("app.restore --reindex")
    code, out = run(capsys, db_file=db_file)
    assert "지금 DB: 색인만 상했습니다" in out
    assert "app.restore --reindex" in out.splitlines()[2]
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert "5 복구 전 백업(색인을 다시 만든 사본)" in out
    assert business(db_file) == before
    [pre] = pre_restore_files(db_file)
    meta, memory = opened(pre)
    assert meta["kind"] == "pre-restore"
    assert memory.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    memory.close()
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE detail LIKE '복구 전 기록%상한 날'") == [
        ("복구 전 기록: 상한 날",)
    ]
    code, out = run(capsys, pre, db_file=db_file)
    assert code == 0
    assert "2-1-07 강하루: 다시 나타남(알림 1)" in out
    assert "3-2-12 서도담: 다시 나타남(케이스 1)" in out


def test_reindex_fixes_an_index_only_damage(made, capsys):
    db_file, _backup, _ = made
    index_damaged(db_file)
    damaged = db_file.read_bytes()
    rows = business(db_file)
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 0
    assert "고쳤습니다" in out
    assert "14일 뒤 지움" in out
    assert business(db_file) == rows
    assert raw(db_file, "PRAGMA integrity_check") == [("ok",)]
    [evidence] = pre_restore_files(db_file)
    meta, data = backup_format.open_sealed(evidence.read_bytes())
    assert meta["kind"] == backups.REINDEX_KIND
    assert data == damaged
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'reindex_db'") == [
        (f"명령, {restore._user()}, 색인 다시 만듦, 보관: {evidence.name}",)
    ]
    code, out = run(capsys, evidence, db_file=db_file)
    assert code == 1
    assert "보관 파일입니다" in out
    folder = backups.folder_for(db_file)
    backups.prune(folder, "school", now_kst())
    assert evidence.exists()
    backups.prune(folder, "school", now_kst() + timedelta(days=15))
    assert not evidence.exists()
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 0
    assert "고칠 것이 없습니다" in out
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_reindex_refuses_other_damage_and_duplicates(made, capsys):
    db_file, _backup, _ = made
    index_damaged(db_file, duplicate=True)
    before = db_file.read_bytes()
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1
    assert "색인을 다시 만들지 못했습니다(UNIQUE constraint failed: cases.student_id)" in out
    assert "백업으로 복구하세요" in out
    assert db_file.read_bytes() == before
    assert not pre_restore_files(db_file)
    page_damaged(db_file, "audit_logs")
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1
    assert "색인만 상한 것이 아니어서" in out


def test_reindex_says_what_is_wrong_for_each_state(made, capsys):
    db_file, _backup, _ = made
    missing = db_file.with_name("nothere.db")
    code, out = run(capsys, "--reindex", db_file=missing)
    assert code == 1
    assert "파일이 없습니다" in out
    assert not server_lock.lock_file(missing).exists()
    other = crypto.derive_key(os.urandom(32), b"ieumnote/field/v1")
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute(
            "UPDATE students SET concern_group = ? WHERE id = 1",
            (crypto.encrypt(b'"general"', "students.concern_group", key=other),),
        )
        con.execute(
            "UPDATE cases SET risk_level = ? WHERE id = 1", (crypto.encrypt(b'"watch"', "cases.risk_level", key=other),)
        )
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1
    assert "예전 키를 되돌려 넣으면" in out
    assert "색인만 상한 것이 아니어서" not in out


@pytest.mark.parametrize("table", ["session_notes", "memos"])
def test_page_damaged_db_is_compared_table_by_table_and_restored(made, capsys, table):
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(
            RiskAlert(
                student_id=1,
                item_no=9,
                source="assessment_item",
                detail="위기",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
        session.add(
            AssessmentRun(student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, 9))
        )
        session.add(
            AuditLog(
                counselor_id=1,
                action="view_case",
                target_type="case",
                target_id=1,
                detail="상한 날",
                created_at=datetime(2026, 10, 30, 10, 20),
            )
        )
    [(lost,)] = raw(db_file, "SELECT max(id) FROM assessment_runs")
    page_damaged(db_file, table)
    damaged = db_file.read_bytes()
    name = restore_changes.TABLE_NAME[table]
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12), 검사 1" in out
    assert f"지금 DB에서 읽지 못해 견주지 못한 표: {name}" in out
    assert "이 복구는 되돌릴 수 없습니다" in out
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert "되돌릴 수 없습니다" in out
    assert business(db_file) == before
    assert ("홈 메모: 지금 DB에서 읽지 못해 옮기지 못함" in out) == (table == "memos")
    for counselor in (1, 2):
        assert any(f"지금 DB의 {name} 표를 읽지 못했습니다" in memo for memo in memo_texts(db_file, counselor)), (
            counselor
        )
    [evidence] = pre_restore_files(db_file)
    meta, data = backup_format.open_sealed(evidence.read_bytes())
    assert meta["kind"] == restores.RAW_KIND
    assert data == damaged
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE detail = '복구 전 기록: 상한 날'") == [(1,)]
    assert raw(db_file, "SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")[0][0] >= lost
    code, out = run(capsys, evidence, db_file=db_file)
    assert code == 1
    assert "보관 파일입니다" in out


def test_stale_temp_files_are_removed_and_leftovers_reported(made, capsys):
    db_file, backup, _ = made
    stale, fresh = db_file.with_name("school-복구중-99998.db"), db_file.with_name("school-복구중-99999.db")
    for path in (stale, fresh):
        path.write_bytes(b"plain")
    old = datetime.now().timestamp() - 7200
    os.utime(stale, (old, old))
    restores.left_behind.append(db_file.with_name("school-복구중-1.db"))
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert not stale.exists()
    assert fresh.exists()
    assert "평문 임시 파일을 지우지 못했습니다" in out
    assert "school-복구중-1.db" in out
    assert restores.left_behind == []
    assert f'다른 복구 창이 남긴 임시 DB 사본(평문): "{fresh}"' in out
    code, out = run(capsys, db_file=db_file)
    assert f'임시 DB 사본(평문): "{fresh}"' in out
    fresh.unlink()


def test_server_start_reports_leftover_temp_copies(made, monkeypatch, caplog):
    db_file, _backup, _ = made
    left = db_file.with_name("school-복구중-99999.db")
    left.write_bytes(b"plain")
    with served(db_file, monkeypatch) as client:
        assert client.get("/api/health").status_code == 200
    assert "지난 복구가 남긴 임시 DB 사본(평문)" in caplog.text
    assert str(left) in caplog.text
    left.unlink()


@pytest.mark.parametrize("table", ["students", "counselors"])
def test_unreadable_student_or_counselor_table_uses_the_backup(made, capsys, table):
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(
            RiskAlert(
                student_id=1,
                item_no=9,
                source="assessment_item",
                detail="위기",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
        session.add(
            AuditLog(
                counselor_id=1,
                action="view_case",
                target_type="case",
                target_id=1,
                detail="상한 날",
                created_at=datetime(2026, 10, 30, 10, 20),
            )
        )
        alert = session.get(RiskAlert, 1)
        alert.acknowledged_by, alert.acknowledged_at = 1, datetime(2026, 10, 30, 10, 15)
    page_damaged(db_file, table)
    code, out = run(capsys, backup, db_file=db_file)
    said = "학생 명단 표를 읽지 못해" if table == "students" else "상담사 계정 표를 읽지 못해"
    assert code == 0
    assert said in out
    assert "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in out
    assert "먼저 볼 학생 1명" in out
    assert "  담당상담사 <me@school.kr>" in out.splitlines()
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert business(db_file) == {**before, "risk_alerts": business(db_file)["risk_alerts"]}
    assert "알림 확인 1건은 그대로" in out
    assert raw(db_file, "SELECT counselor_id, detail FROM audit_logs WHERE detail = '복구 전 기록: 상한 날'") == [
        (1, "복구 전 기록: 상한 날")
    ]
    assert raw(db_file, "SELECT acknowledged_by FROM risk_alerts WHERE id = 1") == [(1,)]
    assert any("2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in memo for memo in memo_texts(db_file, 1))


def test_unreadable_db_is_sealed_whole_and_replaced(made, capsys):
    db_file, backup, before = made
    data = bytearray(db_file.read_bytes())
    data[:100] = b"\x00" * 100
    db_file.write_bytes(bytes(data))
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "견주지 못했습니다. 지금 DB가 열리지 않습니다" in out
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert business(db_file) == before
    assert "되돌릴 수 없습니다" in out
    [evidence] = pre_restore_files(db_file)
    assert backup_format.open_sealed(evidence.read_bytes())[1] == bytes(data)
    [(seq,)] = raw(db_file, "SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")
    assert seq >= restores.SEQ_GAP


def test_restore_waits_for_the_server_to_be_stopped(made, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        session.add(Memo(counselor_id=1, content="백업 뒤 메모", created_at=datetime(2026, 10, 30, 8)))
    after = db_file.read_bytes()
    lock = server_lock.hold(db_file)
    try:
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    finally:
        server_lock.release(lock)
    assert code == 1
    assert f"서버가 켜져 있거나 다른 복구가 도는 중입니다(서버 PID {os.getpid()}" in out
    assert f"Stop-Process -Id {os.getpid()}" in out
    assert db_file.read_bytes() == after
    assert not pre_restore_files(db_file)


def test_lock_note_names_the_reload_watcher(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    with monkeypatch.context() as patched:
        patched.setattr(server_lock.multiprocessing, "parent_process", lambda: types.SimpleNamespace(pid=4321))
        lock = server_lock.hold(db_file)
    try:
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    finally:
        server_lock.release(lock)
    assert code == 1
    assert f"(서버 PID {os.getpid()}(감시 PID 4321), " in out
    assert "taskkill /PID 4321 /T /F" in out
    assert "Stop-Process" not in out


def test_restore_refuses_without_a_lock_file(made, monkeypatch, capsys):
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(server_lock, "hold", lambda *_args, **_kwargs: None)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 1
    assert "서버 잠금 파일을 열 수 없어 바꾸지 않았습니다" in out
    assert business(db_file) == before
    assert f'"{server_lock.lock_file(db_file)}"' in out
    assert "이 파일을 지우고" in out
    assert "담당자에게" not in out


def test_bad_backup_files_are_refused(made, tmp_path, capsys):
    db_file, backup, before = made
    blob = backup.read_bytes()
    cases = {
        "다른 키로 만든 백업입니다": blob[:10] + bytes(8) + blob[18:],
        "백업 파일이 손상됐습니다": blob[:-40] + bytes([blob[-40] ^ 1]) + blob[-39:],
        "끝까지 쓰이지 않았거나": blob[:-10],
        "이음노트 백업 파일이 아닙니다": b"hello",
    }
    for index, (message, data) in enumerate(cases.items()):
        bad = tmp_path / f"bad{index}.inbak"
        bad.write_bytes(data)
        code, out = run(capsys, bad, db_file=db_file)
        assert code == 1 and message in out, message
    code, out = run(capsys, tmp_path / "없는파일.inbak", db_file=db_file)
    assert code == 1
    assert "백업 파일이 없습니다" in out
    copy = tmp_path / "src" / "copy.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(db_file.read_bytes())
    index_damaged(copy)
    code, out = run(capsys, sealed(copy, tmp_path / "damaged.inbak"), db_file=db_file)
    assert code == 1
    assert "백업 안의 DB에 이상이 있습니다" in out
    assert business(db_file) == before
    assert not pre_restore_files(db_file)


def test_backup_with_a_value_this_key_cannot_open(made, capsys):
    db_file, _backup, _ = made
    foreign = crypto.encrypt(
        "남의 키".encode(), "session_notes.content", key=crypto.derive_key(os.urandom(32), b"ieumnote/field/v1")
    )
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE session_notes SET content = ? WHERE id = 1", (foreign,))
    bad = backups.run(db_file, "manual")
    before = business(db_file)
    code, out = run(capsys, bad, db_file=db_file)
    assert code == 1
    assert "session_notes.content 1개" in out
    assert "남의 키" not in out
    assert business(db_file) == before


def test_unknown_or_missing_step_is_refused(made, tmp_path, capsys):
    db_file, _backup, before = made
    copy = tmp_path / "src" / "copy.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(db_file.read_bytes())
    stamp(copy, "f0e9d8c7b6a5")
    code, out = run(capsys, sealed(copy, tmp_path / "newer.inbak"), db_file=db_file)
    assert code == 1
    assert "모르는 마이그레이션 단계(f0e9d8c7b6a5)" in out
    with closing(sqlite3.connect(copy)) as con, con:
        con.execute("DROP TABLE alembic_version")
    code, out = run(capsys, sealed(copy, tmp_path / "none.inbak"), db_file=db_file)
    assert code == 1
    assert "마이그레이션 단계가 없습니다" in out
    assert "다른 백업을 고르세요" in out
    assert business(db_file) == before


def no_usb(monkeypatch, db_file):
    monkeypatch.setattr(backups, "BACKUP_DIR", str(db_file.parent / "없는USB" / "이음노트백업"))


def full_disk(monkeypatch, _db_file):
    monkeypatch.setattr(
        backups.shutil, "disk_usage", lambda _folder: backups.shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000)
    )


def bad_write(monkeypatch, _db_file):
    real = backups._write_file

    def flipped(path, blob):
        real(path, blob[:-1] + bytes([blob[-1] ^ 1]))

    monkeypatch.setattr(backups, "_write_file", flipped)


@pytest.mark.parametrize(
    "trouble, said",
    [
        (no_usb, "백업 폴더가 보이지 않습니다"),
        (full_disk, "디스크 공간이 모자랍니다"),
        (bad_write, "쓴 파일을 다시 열어 보지 못했습니다"),
    ],
)
@pytest.mark.parametrize("damaged", [False, True])
def test_no_pre_restore_copy_no_restore(made, monkeypatch, capsys, trouble, said, damaged):
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(
            SessionNote(
                case_id=1,
                counselor_id=1,
                held_at=datetime(2026, 10, 30, 10),
                content="오늘 위기 상담",
                created_at=datetime(2026, 10, 30, 10),
            )
        )
    if damaged:
        page_damaged(db_file, "memos")
    code_text = confirmed(capsys, db_file, backup)
    before = db_file.read_bytes()
    trouble(monkeypatch, db_file)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 1 and "복구 전 백업을 만들지 못해 바꾸지 않았습니다" in out and said in out, out
    assert "지금 백업" not in out
    assert "담당자에게" not in out
    assert db_file.read_bytes() == before
    assert not pre_restore_files(db_file)
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_preview_without_a_backup_folder_gives_no_restore_command(made, monkeypatch, capsys):
    db_file, backup, _ = made
    no_usb(monkeypatch, db_file)
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 1
    assert "백업 폴더가 보이지 않습니다" in out
    assert "지금은 복구할 수 없습니다" in out
    assert "--yes" not in out


def test_other_key_db_is_not_replaced(made, monkeypatch, capsys):
    db_file, backup, _ = made
    other = crypto.derive_key(os.urandom(32), b"ieumnote/field/v1")
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute(
            "UPDATE students SET concern_group = ? WHERE id = 1",
            (crypto.encrypt(b'"general"', "students.concern_group", key=other),),
        )
        con.execute(
            "UPDATE cases SET risk_level = ? WHERE id = 1", (crypto.encrypt(b'"watch"', "cases.risk_level", key=other),)
        )
    before = db_file.read_bytes()
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0
    assert "예전 키를 되돌려 넣는 것이 먼저입니다" in out
    assert "--yes" not in out.split("미리 보기만 했습니다")[1]
    monkeypatch.setattr(restore, "confirm_code", lambda *_args: "AAAA")
    code, out = run(capsys, backup, "--yes", "AAAA", db_file=db_file)
    assert code == 1
    assert "지금 DB가 이 DATA_KEY로 열리지 않습니다" in out
    assert db_file.read_bytes() == before
    assert not pre_restore_files(db_file)


def test_busy_db_is_not_compared_or_replaced(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 0.3)
    holder = sqlite3.connect(db_file, timeout=0.1)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        code, out = run(capsys, backup, db_file=db_file)
        assert code == 0
        assert "견주지 못했습니다. 다른 프로그램이 지금 DB를 쓰고 있어" in out
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
        assert code == 1
    finally:
        holder.rollback()
        holder.close()
    assert not pre_restore_files(db_file)


def test_too_big_db_is_refused(made, monkeypatch, capsys):
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(backup_format, "MAX_BYTES", 1000)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 1
    assert business(db_file) == before


def test_lock_is_held_through_the_swap(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    real, seen = restores.swap_in_place, []
    engine = make_engine(f"sqlite:///{db_file}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(server_lock, "SERVER_WAIT", 0.2)

    def watched(new, path):
        with pytest.raises(server_lock.Held):
            server_lock.hold(path)
        with pytest.raises(RuntimeError, match="복구 중"):
            with TestClient(main.app):
                pass
        seen.append(True)
        real(new, path)

    monkeypatch.setattr(restores, "swap_in_place", watched)
    code, _out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    engine.dispose()
    assert code == 0
    assert seen == [True]


def test_failure_right_before_the_swap_changes_nothing(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    after = business(db_file)

    def broken(*_args):
        raise RuntimeError("일부러")

    monkeypatch.setattr(restores, "swap_in_place", broken)
    with pytest.raises(RuntimeError, match="일부러"):
        restore.main([str(backup), "--yes", code_text], db_file=db_file)
    capsys.readouterr()
    assert business(db_file) == after
    assert leftovers(db_file) == []
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_another_program_reading_the_db_stops_the_swap(made, monkeypatch, capsys):
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    after = business(db_file)
    monkeypatch.setattr(restores, "SWAP_SECONDS", 0.3)
    reader = sqlite3.connect(db_file, check_same_thread=False)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM students").fetchone()
    release = threading.Timer(5, reader.rollback)
    release.start()
    started = datetime.now()
    try:
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    finally:
        release.cancel()
        release.join()
        reader.close()
    assert code == 1
    assert "다른 프로그램이 DB를 열고 있습니다" in out
    assert datetime.now() - started < timedelta(seconds=8)
    assert business(db_file) == after
    assert not pre_restore_files(db_file)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0
    assert business(db_file) == before


def test_swap_that_finishes_after_the_deadline_is_kept(made, monkeypatch, capsys):
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(restores, "SWAP_SECONDS", -1)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0
    assert "복구했습니다" in out
    assert business(db_file) == before
    assert len(pre_restore_files(db_file)) == 1


def test_untouched_claim_is_checked_before_dropping_the_copy(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    real = restores.swap_in_place

    def finished_then_stopped(new, path):
        real(new, path)
        raise restores.Untouched("일부러")

    monkeypatch.setattr(restores, "swap_in_place", finished_then_stopped)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    [pre] = pre_restore_files(db_file)
    assert code == 1
    assert f'복구 전 백업은 남겨 두었습니다: "{pre}"' in out
    assert "미리 보기부터 다시" in out


def test_failed_check_after_the_swap_points_to_the_undo(made, monkeypatch, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)

    def refuse(_connection):
        raise RuntimeError("일부러 서지 않음")

    monkeypatch.setattr("app.check_encryption.startup_check", refuse)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    [pre] = pre_restore_files(db_file)
    assert code == 1
    assert "서버 시작 검사를 통과하지 못했습니다: 일부러 서지 않음" in out
    assert f'app.restore "{pre}"' in out


def test_backup_of_another_db_name_is_flagged(made, tmp_path, capsys):
    db_file, _backup, _ = made
    code, out = run(capsys, sealed(db_file, tmp_path / "bulk.inbak", db="bulk.db"), db_file=db_file)
    assert code == 0
    assert "이 백업은 다른 DB(bulk.db)에서 만든 것입니다" in out


def test_audit_rows_after_the_backup_are_carried_once(made, capsys):
    db_file, backup, _ = made
    long_detail = "가" * 195
    at = datetime(2026, 10, 30, 9, 5)
    with edit(db_file) as session:
        new_case = Case(student_id=2, risk_level="none", status="open", opened_at=datetime(2026, 10, 30, 9))
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=at)
        session.add_all([new_case, newcomer])
        session.flush()
        session.add_all(
            [
                AuditLog(
                    counselor_id=1,
                    action="view_case",
                    target_type="case",
                    target_id=1,
                    detail="옛 케이스",
                    created_at=at,
                ),
                AuditLog(counselor_id=1, action="open_case", target_type="case", target_id=new_case.id, created_at=at),
                AuditLog(
                    counselor_id=newcomer.id,
                    action="login",
                    target_type="counselor",
                    target_id=newcomer.id,
                    created_at=at,
                ),
                AuditLog(counselor_id=1, action="view_student", target_type="student", target_id=1, created_at=at),
                AuditLog(counselor_id=1, action="view_student", target_type="student", target_id=2, created_at=at),
                AuditLog(
                    counselor_id=1,
                    action="list_students",
                    target_type="counselor",
                    target_id=1,
                    detail=long_detail,
                    created_at=at,
                ),
            ]
        )
        lost_case, newcomer_id = new_case.id, newcomer.id
    code, _out = restore_yes(capsys, db_file, backup)
    assert code == 0
    rows = raw(db_file, "SELECT counselor_id, action, target_type, target_id, detail FROM audit_logs ORDER BY id")
    assert (1, "view_case", "case", 1, "복구 전 기록: 옛 케이스") in rows
    assert (1, "open_case", "case", None, f"복구 전 기록(case #{lost_case} 없음)") in rows
    assert (
        None,
        "login",
        "counselor",
        None,
        f"복구 전 기록(계정 new@school.kr, counselor #{newcomer_id} 없음)",
    ) in rows
    assert sorted(row[3] for row in rows if row[1] == "view_student") == [1, 2]
    [cut] = [row for row in rows if row[1] == "list_students"]
    assert len(cut[4]) <= 200
    assert cut[4].startswith("복구 전 기록: 가")
    assert cut[4].endswith("…")
    assert any(row[1] == "backup" and row[4].startswith("복구 전 기록: 수동, ") for row in rows)
    [pre] = pre_restore_files(db_file)
    with edit(db_file) as session:
        reused = Case(student_id=2, risk_level="none", status="open", opened_at=datetime(2026, 10, 30, 15))
        session.add(reused)
        session.flush()
        assert reused.id == lost_case
        session.add(
            AuditLog(
                counselor_id=1,
                action="view_case",
                target_type="case",
                target_id=reused.id,
                detail="새 케이스",
                created_at=datetime(2026, 10, 30, 15, 1),
            )
        )
    code, _out = restore_yes(capsys, db_file, pre)
    assert code == 0
    rows = raw(db_file, "SELECT action, target_id, detail FROM audit_logs ORDER BY id")
    for action in ("open_case", "login", "list_students"):
        assert sum(1 for row in rows if row[0] == action) == 1, action
    assert sum(1 for row in rows if row[0] == "view_student") == 2
    assert [row for row in rows if row[0] == "list_students"] == [("list_students", 1, long_detail)]
    assert ("view_case", None, f"복구 전 기록(case #{lost_case} 없음): 새 케이스") in rows
    assert sum(1 for row in rows if row[0] == "restore_db") == 2


def test_identical_audit_rows_are_matched_by_count(made, capsys):
    db_file, _backup, _ = made
    at = datetime(2026, 10, 30, 9, 0)
    with edit(db_file) as session:
        session.add(
            AuditLog(counselor_id=1, action="list_students", target_type="counselor", target_id=1, created_at=at)
        )
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.add(
            AuditLog(counselor_id=1, action="list_students", target_type="counselor", target_id=1, created_at=at)
        )
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE action = 'list_students'") == [(2,)]


def test_undo_preview_sees_alerts_whose_numbers_were_reused(made, capsys):
    db_file, backup, _ = made
    with edit(db_file) as session:
        lost = RiskAlert(
            student_id=1, item_no=9, source="assessment_item", detail="잃을 알림", created_at=datetime(2026, 10, 30, 10)
        )
        session.add(lost)
        session.flush()
        lost_id = lost.id
    assert restore_yes(capsys, db_file, backup)[0] == 0
    [pre] = pre_restore_files(db_file)
    with edit(db_file) as session:
        reused = RiskAlert(
            student_id=2,
            item_no=9,
            source="assessment_item",
            detail="새 알림",
            created_at=datetime(2026, 10, 30, 14, 30),
        )
        session.add(reused)
        session.flush()
        assert reused.id == lost_id
    code, out = run(capsys, pre, db_file=db_file)
    assert code == 0
    assert "3-2-12 서도담: 위기 응답 알림 1(10-30 14:30)" in out
    assert "2-1-07 강하루: 다시 나타남(알림 1)" in out
    assert "인쇄하거나 옮겨 적으세요" in out


def test_undo_puts_memos_back_without_doubles(made, capsys):
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Memo(id=2, counselor_id=1, content="지울 메모", created_at=datetime(2026, 10, 1, 10)))
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.delete(session.get(Memo, 2))
    with edit(db_file) as session:
        session.add(Memo(id=2, counselor_id=1, content="보호자에게 내일 전화", created_at=datetime(2026, 10, 30, 8)))
        session.add(
            RiskAlert(
                student_id=1,
                item_no=9,
                source="assessment_item",
                detail="위기",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert any(memo.startswith("복구(") and "로 되돌아간 기록, 2-1-07 강하루" in memo for memo in memo_texts(db_file))
    [pre] = pre_restore_files(db_file)
    code, out = run(capsys, pre, db_file=db_file)
    assert code == 0
    assert "인쇄하거나 옮겨 적으세요" not in out
    code, out = restore_yes(capsys, db_file, pre)
    assert code == 0
    assert "되돌리기라 앞선 복구가 남긴 메모 1줄은 옮기지 않음" in out
    texts = memo_texts(db_file)
    assert texts.count("보호자에게 내일 전화") == 1
    assert not any("로 되돌아간 기록" in memo for memo in texts)
    assert any(
        "로 다시 나타난 기록, 2-1-07 강하루: 다시 나타남(알림 1). 복구 뒤에 다시 적었다면 겹친 것을 지우세요." in memo
        for memo in texts
    )


def test_upgraded_copy_is_secure_too(made):
    db_file, _backup, _ = made
    copy = restores.read_db(db_file)
    try:
        assert copy.execute("PRAGMA secure_delete").fetchone() == (1,)
    finally:
        copy.close()


def test_restored_file_keeps_no_old_memo_text(made, capsys):
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Memo(id=7, counselor_id=1, content="가" * 600, created_at=datetime(2026, 10, 1, 11)))
    backup = backups.run(db_file, "manual")
    [(old,)] = raw(db_file, "SELECT content FROM memos WHERE id = 7")
    with edit(db_file) as session:
        session.get(Memo, 7).content = "나" * 300
    assert old[:200].encode() not in db_file.read_bytes()
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert memo_texts(db_file).count("나" * 300) == 1
    assert old[:200].encode() not in db_file.read_bytes()


def test_alert_acknowledgements_after_the_backup_are_kept(made, capsys):
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        alert = session.get(RiskAlert, 1)
        alert.acknowledged_by, alert.acknowledged_at = 1, datetime(2026, 10, 30, 10, 15)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0
    assert "백업 뒤에 누른 알림 확인 1건은 그대로" in out
    assert raw(db_file, "SELECT acknowledged_by, acknowledged_at FROM risk_alerts WHERE id = 1") == [
        (1, "2026-10-30 10:15:00.000000")
    ]


def test_new_runs_after_restore_do_not_reuse_lost_numbers(made, capsys):
    db_file, backup, _ = made
    with edit(db_file) as session:
        for hour in (10, 11):
            session.add(
                AssessmentRun(
                    student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, hour)
                )
            )
    [(lost,)] = raw(db_file, "SELECT max(id) FROM assessment_runs")
    assert restore_yes(capsys, db_file, backup)[0] == 0
    with edit(db_file) as session:
        run_after = AssessmentRun(
            student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, 12)
        )
        session.add(run_after)
        session.flush()
        assert run_after.id > lost


def test_memos_tell_each_counselor_what_went_back(made, monkeypatch, capsys):
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(
            Student(id=3, name="한이든", school_year=2026, grade=1, class_no=1, number=1, counselor_id=1, created_at=T0)
        )
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.get(Student, 3).name = "한이든나"
        session.add(
            RiskAlert(
                student_id=1,
                item_no=9,
                source="assessment_item",
                detail="위기",
                created_at=datetime(2026, 10, 30, 10, 12),
            )
        )
        session.add(
            RiskAlert(
                student_id=2,
                item_no=9,
                source="assessment_item",
                detail="담당 없음",
                created_at=datetime(2026, 10, 30, 10, 20),
            )
        )
        for number in (1, 2):
            session.add(
                Student(
                    name=f"새학생{number}",
                    school_year=2026,
                    grade=1,
                    class_no=9,
                    number=number,
                    counselor_id=1,
                    created_at=datetime(2026, 10, 30, 9),
                )
            )
        session.add_all(
            [
                Memo(counselor_id=1, content=f"할 일 {number}", created_at=datetime(2026, 10, 2 + number, 9))
                for number in range(5)
            ]
        )
    memos_before = [memo_id for (memo_id,) in raw(db_file, "SELECT id FROM memos")]
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0
    assert "7 상담사 홈 메모(안 한 메모 맨 위): 담당상담사 4줄, 다른상담사 1줄" in out
    assert "상담사는 홈 메모 맨 위의 '복구(" in out

    def memos(counselor: int) -> list[str]:
        return [
            TYPES["memos.content"].process_result_value(value, None)
            for memo_id, value in raw(db_file, "SELECT id, content FROM memos WHERE counselor_id = ?", counselor)
            if memo_id not in memos_before
        ]

    mine, yours = memos(1), memos(2)
    assert any(
        "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in memo and memo.endswith("다시 맞춘 뒤 체크하세요.")
        for memo in mine
    )
    assert any("3-2-12 서도담" in memo for memo in mine)
    assert any("3-2-12 서도담" in memo for memo in yours)
    assert any(
        "백업 뒤에 등록한 학생 2명(1-9-01 새학생1, 1-9-02 새학생2)이 명단에서 빠졌습니다. 필요한 학생이면 다시 등록하세요"
        in memo
        for memo in mine
    )
    assert not any("강하루" in memo for memo in yours)
    assert not any("명단을 다시 올린 뒤" in memo for memo in mine + yours)
    with served(db_file, monkeypatch) as client:
        home = client.get("/api/dashboard", headers={"Authorization": f"Bearer {create_access_token(1)}"}).json()
    first = [memo["content"] for memo in home["memos"][:4]]
    assert (
        "2-1-07 강하루" in first[0]
        and "3-2-12 서도담" in first[1]
        and "1-1-01 한이든나" in first[2]
        and "새학생1" in first[3]
    ), first
    count = len(raw(db_file, "SELECT id FROM memos"))
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert len(raw(db_file, "SELECT id FROM memos")) == count


def test_weekly_check_still_finds_a_failed_file_after_restore():
    name = "이음노트-백업-school-20261029-090000.inbak"
    for detail in (
        f"자동, {name}, 실패: 손상",
        f"복구 전 기록: 자동, {name}, 실패: 손상",
        f"복구 전 기록(계정 a@b.kr): 자동, {name}, 실패: 손상",
        f"자동 · {name} · 실패: 손상",
        f"복구 전 기록(계정 a@b.kr) · 자동 · {name} · 실패: 손상",
    ):
        assert backups._failed_name((datetime(2026, 10, 30), detail)) == name, detail


def test_monthly_report_shows_restores_and_carried_rows(made, capsys):
    db_file, backup, _ = made
    at = now_kst() - timedelta(hours=9)
    with edit(db_file) as session:
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=at)
        session.add(newcomer)
        session.flush()
        session.add_all(
            [
                AuditLog(
                    counselor_id=newcomer.id,
                    action="login",
                    target_type="counselor",
                    target_id=newcomer.id,
                    created_at=at,
                ),
                AuditLog(action="login_failed", target_type="counselor", detail="nobody@school.kr", created_at=at),
                AuditLog(
                    counselor_id=newcomer.id, action="backup", target_type="db", detail="수동, 그 계정", created_at=at
                ),
            ]
        )
    assert restore_yes(capsys, db_file, backup)[0] == 0
    engine = make_engine(f"sqlite:///{db_file}")
    with Session(engine) as session:
        text = audit_report.report(session, f"{now_kst():%Y-%m}")
    engine.dispose()
    assert "DB 복구" in text
    assert "복구 미리 보기" in text
    assert "복구로 옮겨 붙인 줄 5건, 덧붙임이" in text
    assert "(복구 전 계정): 로그인 1" in text
    assert "(복구 전 계정): backup 1" in text
    assert "로그인 실패" in text
    assert "(없는 계정)" in text


def test_output_is_cp949_safe_in_a_redirected_window(made):
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(
            Student(
                name="Zoë Nguyễn",
                school_year=2026,
                grade=1,
                class_no=1,
                number=1,
                counselor_id=1,
                created_at=datetime(2026, 10, 30, 9),
            )
        )
        session.add(
            AuditLog(
                action="login_failed",
                target_type="counselor",
                detail="zoë@school.kr",
                created_at=now_kst() - timedelta(hours=9),
            )
        )
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        "BACKUP_DIR": "",
        "PYTHONUTF8": "0",
        "PYTHONIOENCODING": "cp949",
    }
    for args in ([], [str(backup)]):
        done = subprocess.run([sys.executable, "-m", "app.restore", *args], cwd=BACKEND, env=env, capture_output=True)
        out = done.stdout.decode("cp949")
        assert done.returncode == 0 and b"Error" not in done.stderr, done.stderr[-1000:]
    report = subprocess.run(
        [sys.executable, "-m", "app.audit_report", f"{now_kst():%Y-%m}"], cwd=BACKEND, env=env, capture_output=True
    )
    assert report.returncode == 0 and report.stdout.decode("cp949").startswith("접속기록 점검 "), report.stderr[-1000:]
    assert "1-1-01 Zo? Nguy?n: 새로 등록" in out
    assert "?" not in out.replace("Zo? Nguy?n", "")
