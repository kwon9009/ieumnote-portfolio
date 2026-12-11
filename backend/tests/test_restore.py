"""복구 명령 (F5-2c) — python -m app.restore: 백업 목록, 미리 보기(학생마다 바뀌는 것, 확인 글자), --yes(복구 전 백업 → 접속기록, 알림 확인 ·
순번, 홈 메모 → 바꿔 넣기 → 다시 검사), --reindex(색인만 상한 DB 고치기).

명령은 프로세스 안에서 restore.main(…, db_file=)로 부른다 — 대상 DB를 늘 직접 줘서 개발 DB로 가는 길이 없게(conftest의 DATABASE_URL 가드도 지킨다).
출력은 모든 길에서 윈도 기본 인코딩(cp949)으로 바뀌는지 본다(run). cp949 하위 프로세스 하나와 옛 이행 단계(alembic)만 하위 프로세스로 돌린다.
시각(만든 시각, 연 시각, 시작 시각)은 직접 넣는다 — 기본값은 초 단위라 같은 초에 지우고 다시 쓴 줄이 '같은 줄'이 된다.
"""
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
from app.models import (Assessment, AssessmentRun, AuditLog, Case, Counselor, ExternalResult, Memo, RiskAlert, ScheduleItem, SchoolSeal, SessionNote,
                        Student, StudentEnrollment)

BACKEND = Path(__file__).resolve().parents[1]
HEAD = restores.code_head()[0]
PLAIN_STEP = "d0e1f2a3b4c5"   # 칸 암호화 바로 앞 이행 단계
SECRET = "SECRET-7f3a"         # 내용 칸에 넣는 표지 — 출력, 메모 줄에 나오면 안 된다
TYPES = {f"{table}.{column}": column_type for table, column, column_type in encrypted_columns()}
T0 = datetime(2026, 10, 1, 9)   # 백업 전 기록의 시각


def raw(path: Path, sql: str, *params) -> list:
    with closing(sqlite3.connect(path)) as con, con:   # with만 쓰면 연결이 닫히지 않아 윈도에서 그 DB를 지우거나 바꾸지 못한다
        return con.execute(sql, params).fetchall()


def stamp(path: Path, step: str = HEAD) -> None:
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        con.execute("DELETE FROM alembic_version")
        con.execute("INSERT INTO alembic_version VALUES (?)", (step,))


@contextmanager
def edit(path: Path):
    """백업 뒤의 하루 — 앱 타입(암호화)을 거쳐 고친다"""
    engine = make_engine(f"sqlite:///{path}")
    with Session(engine) as session:
        yield session
        session.commit()
    engine.dispose()


def build(path: Path) -> None:
    """가상 학교 DB(이행 단계 = 코드의 head): 상담사 둘, 학생 둘(한 명은 담당 없음), 케이스, 일지 둘, 검사, 알림, 메모, 접속기록"""
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()
    stamp(path)
    with edit(path) as session:
        me = Counselor(email="me@school.kr", name="담당상담사", password_hash="hash-1", created_at=T0)
        you = Counselor(email="you@school.kr", name="다른상담사", password_hash="hash-2", created_at=T0)
        session.add_all([me, you, Assessment(id="phq_a", name="PHQ-A", definition={}, version="1")])
        session.flush()
        haru = Student(name="강하루", school_year=2026, grade=2, class_no=1, number=7, counselor_id=me.id, concern_group="general", created_at=T0)
        dam = Student(name="서도담", school_year=2026, grade=3, class_no=2, number=12, created_at=T0)   # 담당 없음
        session.add_all([haru, dam])
        session.flush()
        case = Case(student_id=haru.id, risk_level="watch", status="open", opened_at=T0)
        session.add(case)
        session.flush()
        session.add_all([SessionNote(case_id=case.id, counselor_id=me.id, held_at=datetime(2026, 10, 2, 10), content=f"첫 상담 {SECRET}", created_at=T0),
                         SessionNote(case_id=case.id, counselor_id=me.id, held_at=datetime(2026, 10, 9, 10), content=f"둘째 상담 {SECRET}", created_at=T0)])
        run = AssessmentRun(student_id=haru.id, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 2, 11), finished_at=datetime(2026, 10, 2, 11, 10))
        session.add(run)
        session.flush()
        session.add_all([RiskAlert(student_id=haru.id, run_id=run.id, item_no=9, source="assessment_item", detail=f"PHQ-A 9번 {SECRET}", created_at=datetime(2026, 10, 2, 11, 10)),
                         Memo(counselor_id=me.id, content=f"보호자 연락 {SECRET}", created_at=T0),
                         AuditLog(counselor_id=me.id, action="view_case", target_type="case", target_id=case.id, created_at=T0)])


def business(path: Path) -> dict:
    """접속기록, 순번, 메모를 뺀 모든 표의 줄(DB 그대로의 값 — 암호문도 글자 그대로). 메모는 복구가 '되돌아간 기록'을 더하므로 따로 본다"""
    tables = [name for (name,) in raw(path, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN ('audit_logs', 'sqlite_sequence', 'memos') ORDER BY name")]
    return {table: raw(path, f"SELECT * FROM {table} ORDER BY rowid") for table in tables}


def sealed(source: Path, out: Path, **meta) -> Path:
    """DB 파일 바이트를 백업 형식으로(메타를 고쳐서) — 옛 이행 단계, 다른 DB 이름, 보관 파일, 상한 DB 같은 백업을 만든다"""
    data = source.read_bytes()
    out.write_bytes(backup_format.seal(data, {"made": now_kst().isoformat(), "db": "school.db", "step": HEAD, "kind": "manual", "bytes": len(data), **meta}))
    return out


def pre_restore_files(path: Path) -> list[Path]:
    return sorted((path.parent / "backups").glob("이음노트-복구전-*.inbak"))


def opened(path: Path) -> tuple[dict, sqlite3.Connection]:
    meta, data = backup_format.open_sealed(path.read_bytes())
    memory = sqlite3.connect(":memory:")
    memory.deserialize(data)
    return meta, memory


def leftovers(path: Path) -> list[str]:
    """DB 폴더에 남은 임시, 평문 사본(복구중 임시 파일, 다른 .db)"""
    return sorted(item.name for item in path.parent.iterdir() if "복구중" in item.name or (item.suffix == ".db" and item != path))


def run(capsys, *args, db_file: Path) -> tuple[int, str]:
    """명령 한 번 — (끝 코드, 출력). 출력은 cp949로 바뀌어야 한다(결과를 파일로 돌린 윈도 창 — 긴 줄표 같은 글자가 '?'가 되지 않게)"""
    code = restore.main([str(arg) for arg in args], db_file=db_file)
    out = capsys.readouterr().out
    out.encode("cp949")
    return code, out


def confirmed(capsys, db_file: Path, backup: Path) -> str:
    """미리 보기 끝에 나온 확인 글자"""
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0, out
    return re.findall(r"--yes ([A-Z2-7]{4})", out)[-1]


def memo_texts(path: Path, counselor: int | None = None) -> list[str]:
    """홈 메모 글(풀어서) — counselor를 주면 그 상담사의 것만"""
    rows = raw(path, "SELECT counselor_id, content FROM memos ORDER BY id")
    return [TYPES["memos.content"].process_result_value(value, None) for who, value in rows if counselor in (None, who)]


@contextmanager
def served(db_file: Path, monkeypatch):
    """그 DB로 켠 서버(lifespan까지) — 화면이 부르는 주소를 그대로 부른다"""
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
    """미리 보기 → 나온 확인 글자로 --yes"""
    return run(capsys, backup, "--yes", confirmed(capsys, db_file, backup), db_file=db_file)


def index_damaged(path: Path, duplicate: bool = False) -> None:
    """색인만 어긋난 DB: '학생마다 진행 중 케이스 하나' 색인을 스키마에서 감춘 채 줄을 넣고 되돌린다(표는 멀쩡 — REINDEX로 고쳐진다).
    duplicate면 같은 학생에게 진행 중 케이스를 하나 더 넣는다(REINDEX도 UNIQUE로 실패한다)"""
    with closing(sqlite3.connect(path)) as con:
        row = con.execute("SELECT type, name, tbl_name, rootpage, sql FROM sqlite_schema WHERE name = 'uq_cases_one_active_per_student'").fetchone()
        con.execute("PRAGMA writable_schema=ON")
        con.execute("DELETE FROM sqlite_schema WHERE name = 'uq_cases_one_active_per_student'")
        con.commit()
    with closing(sqlite3.connect(path)) as con:
        student = 1 if duplicate else 2
        token = raw(path, "SELECT risk_level FROM cases WHERE id = 1")[0][0]
        con.execute("INSERT INTO cases (student_id, opened_at, status, risk_level) VALUES (?, '2026-10-30 09:30:00', 'open', ?)", (student, token))
        con.commit()
        con.execute("PRAGMA writable_schema=ON")
        con.execute("INSERT INTO sqlite_schema (type, name, tbl_name, rootpage, sql) VALUES (?, ?, ?, ?, ?)", row)
        con.commit()
    with pytest.raises(backups.BackupError) as error:
        backups.snapshot(path)
    assert error.value.kind == "db_check"


def page_damaged(path: Path, table: str = "session_notes") -> None:
    """한 표의 페이지를 0xFF로 덮는다(그 표만 못 읽고 나머지는 읽힌다)"""
    [(root,)] = raw(path, "SELECT rootpage FROM sqlite_master WHERE name = ?", table)
    data = bytearray(path.read_bytes())
    data[(root - 1) * 4096: root * 4096] = b"\xff" * 4096
    path.write_bytes(bytes(data))
    with pytest.raises(backups.BackupError) as error:
        backups.snapshot(path)
    assert error.value.kind in ("db_check", "unreadable")


@pytest.fixture
def made(tmp_path):
    """(DB 파일, 그 DB의 백업, 백업 때의 업무 표)"""
    db_file = tmp_path / "school.db"
    build(db_file)
    backup = backups.run(db_file, "manual")
    return db_file, backup, business(db_file)


@pytest.fixture(scope="session")
def old_db(tmp_path_factory) -> Path:
    """칸 암호화 전(PLAIN_STEP) DB 하나 — alembic으로 한 번만 만들고 테스트마다 복사해 쓴다. 학생 하나(평문 관심군)"""
    path = tmp_path_factory.mktemp("old") / "school.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", PLAIN_STEP], cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr[-2000:]
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("INSERT INTO students (name, school_year, grade, class_no, number, concern_group, suicide_risk) VALUES ('옛학생', 2026, 1, 1, 3, 'priority', 0)")
    return path


def old_backup(old_db: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "src" / "school.db"   # DB 폴더 밖에 — DB 폴더의 평문 사본은 테스트가 남은 것으로 본다
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(old_db.read_bytes())
    return sealed(copy, tmp_path / "old.inbak", step=PLAIN_STEP)


# ── 목록, 쓰는 법 ───────────────────────────────────────────

def test_list_shows_backups_newest_first(made, capsys):
    """인자 없이: 이 DB의 백업이 새것부터, 만든 방법, 다른 키, 복구 전, 상한 DB 보관 표시, 따옴표 친 경로, 가장 새 백업의 미리 보기 명령. DB는 그대로"""
    db_file, backup, before = made
    folder = db_file.parent / "backups"
    other = folder / "이음노트-백업-school-20261001-090000.inbak"
    blob = backup_format.seal(b"x" * 40, {"kind": "auto"})
    other.write_bytes(blob[:10] + bytes(8) + blob[18:])   # 키 표시만 다른 파일
    (folder / "이음노트-복구전-school-20261002-090000.inbak").write_bytes(backup_format.seal(b"x" * 40, {"kind": "pre-restore"}))
    (folder / "이음노트-복구전-school-20261003-090000.inbak").write_bytes(backup_format.seal(b"x" * 40, {"kind": restores.RAW_KIND}))
    code, out = run(capsys, db_file=db_file)
    lines = [line for line in out.splitlines() if line.startswith("  ")]
    assert code == 0 and f'"{backup}"' in lines[0] and "수동" in lines[0]
    assert "상한 DB 보관(복구에 쓰지 않음)" in lines[1] and "복구 전" in lines[2] and "다른 키(이 키로 열 수 없음)" in lines[3]
    assert f'app.restore "{backup}"' in out and business(db_file) == before
    assert out.splitlines()[1] == "지금 DB: 이상 없음" and "복구 전 보관 파일 2개(가장 오래된 것 2026-10-02, " in out and "앱이 지우지 않습니다" in out


def test_list_when_the_usb_is_missing(made, monkeypatch, capsys):
    """백업 폴더(USB)가 없으면 '백업 없음'처럼 비지 않고 경로와 할 일을 말한다 — 상담사 화면의 '지금 백업'이 아니라 명령에 맞는 문장"""
    db_file, _backup, _ = made
    monkeypatch.setattr(backups, "BACKUP_DIR", str(db_file.parent / "없는USB" / "이음노트백업"))
    code, out = run(capsys, db_file=db_file)
    assert code == 1 and "백업 폴더가 보이지 않습니다" in out and "없는USB" in out and "USB를 꽂고 같은 명령을 다시 하세요" in out
    assert "$env:BACKUP_DIR=" in out and "지금 백업" not in out and "담당자에게" not in out


def test_drive_hint_uses_the_real_folder():
    """USB 드라이브 글자가 바뀐 날의 예시는 실제 폴더 경로에서 드라이브 글자만 바꾼 것(그대로 붙여 넣어도 폴더 이름이 맞게)"""
    hint = restores._drive_hint(Path("E:/상담실 백업/이음노트"))
    assert "(예: E: → F:)" in hint and "$env:BACKUP_DIR='F:\\상담실 백업\\이음노트'" in hint
    assert "(예: F: → G:)" in restores._drive_hint(Path("F:/이음노트백업"))


def test_wrong_usage(capsys, tmp_path):
    """--yes만, 파일 둘, 확인 글자 없는 --yes → 쓰는 법(끝 코드 2)"""
    for args in (["--yes"], ["a", "b"], ["a.inbak", "--yes"], ["a.inbak", "--yes", "--reindex"]):
        assert restore.main(args, db_file=tmp_path / "x.db") == 2, args
    out = capsys.readouterr().out
    out.encode("cp949")   # 결과를 파일로 돌려도 '?'가 생기지 않는 글자만
    assert "쓰는 법" in out and "<확인>" in out and "--reindex" in out


def test_restore_refuses_root(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(restore, "running_as_root", lambda: True)
    assert restore.main([], db_file=tmp_path / "x.db") == 1
    assert "root로는 돌리지 않습니다" in capsys.readouterr().out


# ── 미리 보기 ────────────────────────────────────────────────

def test_preview_changes_nothing_but_one_audit_row(made, monkeypatch, capsys):
    """미리 보기는 DB를 바꾸지 않는다(접속기록 restore_check 한 줄만 — 누가: OS 계정, 어디서: SSH로 들어온 PC) — 서버가 켜져 있어도(서버 잠금을 쥔 채) 된다.
    끝에 확인 글자가 든 명령"""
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
    assert code == 0 and "미리 보기만 했습니다(지금 DB는 그대로)" in out and re.search(rf'app\.restore "{re.escape(str(backup))}" --yes [A-Z2-7]{{4}}', out)
    assert business(db_file) == after and raw(db_file, "SELECT * FROM memos") == memos
    assert len(raw(db_file, "SELECT id FROM audit_logs")) == rows + 1
    assert raw(db_file, "SELECT counselor_id, target_type, ip, detail FROM audit_logs WHERE action = 'restore_check'") == [
        (None, "db", "192.168.0.5", f"명령, {restore._user()}, {backup.name}, 미리 보기")]
    assert not pre_restore_files(db_file) and leftovers(db_file) == []


def test_nothing_changes_says_so(made, capsys):
    """바뀐 것이 없을 때만 '없음' — 학생별 줄이 없는 표(검사 목록)가 바뀌어도 '없음'이라고 하지 않는다"""
    db_file, backup, _ = made
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "4 복구하면 바뀌는 것: 없음" in out and "먼저 볼 학생" not in out
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE assessments SET version = '2' WHERE id = 'phq_a'")
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "학생과 상관없는 것: 검사 목록 바뀜" in out and "없음(" not in out


def test_seal_change_is_reported_by_name(made, capsys):
    """직인 그림 (F25-q): 백업 뒤에 올리거나 바꾼 직인 그림은 학생과 상관없는 것으로 '직인 그림 바뀜'이라 알린다(표 이름을 그대로 보이지 않는다)"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(SchoolSeal(id=1, content_type="image/png", size=4, data=b"seal", uploaded_by=1, uploaded_at=datetime(2026, 10, 30, 9)))
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "학생과 상관없는 것: 직인 그림 바뀜" in out and "school_seals" not in out and "없음(" not in out


def many(path: Path) -> dict:
    """규칙 하나 = 학생 한 명(학년 1, 번호가 규칙 번호). 백업 전 상태를 만든다 — 학생 번호를 돌려준다"""
    ids = {}
    with edit(path) as session:
        me, you = session.query(Counselor).order_by(Counselor.id).all()
        for number in range(2, 19):
            owner = None if number in (3, 18) else (you.id if number == 4 else me.id)
            student = Student(name=f"학생{number:02d}", school_year=2026, grade=1, class_no=5, number=number, counselor_id=owner,
                              concern_group="general" if number == 2 else None, created_at=T0)
            session.add(student)
            session.flush()
            ids[number] = student.id
        for number in (7, 8, 12, 13, 14):
            session.add(Case(id=100 + number, student_id=ids[number], risk_level="watch", status="open", opened_at=T0))
        session.flush()
        for number in (13, 14):
            session.add(SessionNote(id=100 + number, case_id=100 + number, counselor_id=me.id, held_at=T0, content=f"상담 {SECRET}", created_at=T0))
        session.add(AssessmentRun(id=111, student_id=ids[11], assessment_id="phq_a", mode="paper", started_at=T0))
        session.add(ScheduleItem(id=116, counselor_id=me.id, student_id=ids[16], kind="student", starts_at=datetime(2026, 11, 2, 10), created_at=T0))
        session.add(Memo(id=50, counselor_id=me.id, content=f"지울 메모 {SECRET}", created_at=T0))
    return ids


def test_preview_lists_what_each_student_loses(made, capsys):
    """미리 보기: 규칙마다 그 학생 한 줄 — 지금 맡은 상담사(지금 DB 기준)로 묶고, 먼저 볼 학생이 앞, 맨 끝에 '먼저 볼 학생' 요약.
    오늘 시작해 아직 제출 전인 검사는 맨 위에. 내용(일지, 메모, 알림 내용, 케이스 요약, 일정 메모, 외부 결과 요약)은 찍지 않는다"""
    db_file, _backup, _ = made
    ids = many(db_file)
    backup = backups.run(db_file, "manual")
    today = now_kst().replace(microsecond=0)
    with edit(db_file) as session:
        me, you = session.query(Counselor).order_by(Counselor.id).all()
        get = lambda number: session.get(Student, ids[number])   # noqa: E731
        session.add(Student(name="학생01", school_year=2026, grade=1, class_no=5, number=1, counselor_id=me.id, created_at=today))      # 1 새로 등록
        get(2).concern_group = "priority"  # 2 관심군 우선관리군 → 일반관리군(백업 땐 일반)
        get(3).counselor_id = me.id        # 3 담당 풀림(백업 땐 담당 없음)
        get(4).counselor_id = me.id        # 4 담당 → 다른상담사(백업 땐 you)
        get(5).suicide_risk = True         # 5 자살위험 표시 사라짐
        session.add(Case(id=206, student_id=ids[6], risk_level="crisis", status="open", opened_at=datetime(2026, 10, 30, 9), summary=f"요약 {SECRET}"))   # 6 케이스 접수(위험도 위기)
        session.get(Case, 107).risk_level = "crisis"   # 7 위험도 위기 → 관찰
        session.get(Case, 108).status, session.get(Case, 108).closed_at = "closed", datetime(2026, 10, 30, 10)   # 8 종결 → 진행 중
        session.add(RiskAlert(student_id=ids[9], item_no=9, source="assessment_item", detail=f"9번 {SECRET}", created_at=datetime(2026, 10, 30, 10, 12)))   # 9 알림
        session.add(AssessmentRun(id=210, student_id=ids[10], assessment_id="phq_a", mode="paper", started_at=today))   # 10 검사(오늘 시작, 제출 전)
        session.get(AssessmentRun, 111).finished_at = datetime(2026, 10, 30, 11)   # 11 검사 제출 → 제출 전
        session.add(SessionNote(id=212, case_id=112, counselor_id=me.id, held_at=datetime(2026, 10, 30, 13), content=f"새 상담 {SECRET}", created_at=today))   # 12 일지
        session.get(SessionNote, 113).content = f"고친 상담 {SECRET}"   # 13 고친 일지
        session.get(SessionNote, 114).discarded_at = datetime(2026, 10, 30, 14)   # 14 지운 일지 되살아남
        session.add(ScheduleItem(id=215, counselor_id=me.id, student_id=ids[15], kind="student", starts_at=datetime(2026, 10, 31, 14),
                                 note=f"메모 {SECRET}", created_at=today))   # 15 일정
        session.get(ScheduleItem, 116).status = "cancelled"   # 16 일정 바뀜
        session.add(ExternalResult(student_id=ids[17], test_name="MMPI-A", administered_at=datetime(2026, 10, 29), summary=f"요약 {SECRET}",
                                   recorded_by=me.id, created_at=today))   # 17 외부 결과
        session.add(RiskAlert(student_id=ids[18], item_no=9, source="crisis_item_skipped", detail="담당 없는 학생", created_at=datetime(2026, 10, 30, 10, 30)))   # 18 담당 없음 묶음, 건너뜀은 확인 권장
        session.add(ScheduleItem(counselor_id=me.id, kind="admin", title=f"회의 {SECRET}", starts_at=datetime(2026, 10, 31, 15), created_at=today))   # 학생 없는 일정
        session.delete(session.get(Memo, 50))
        me.password_hash = "hash-9"
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=today)
        session.add(newcomer)
    with edit(db_file) as session:
        session.add(Memo(id=50, counselor_id=1, content=f"다른 메모 {SECRET}", created_at=datetime(2026, 10, 30, 8)))   # 지운 메모의 번호를 다시 씀
    code, out = run(capsys, backup, db_file=db_file)
    lines = out.splitlines()
    assert code == 0 and SECRET not in out

    def line(number: int) -> str:
        return next(text for text in lines if f"1-5-{number:02d} 학생{number:02d}:" in text)

    expected = {1: "새로 등록(복구하면 명단에서 빠짐)", 2: "관심군 우선관리군 → 일반관리군", 3: "담당 풀림", 4: "담당 → 다른상담사", 5: "자살위험 표시 사라짐",
                6: "케이스 접수(위험도 위기)", 7: "위험도 위기 → 관찰", 8: "케이스 종결 → 진행 중", 9: "위기 응답 알림 1(10-30 10:12)", 10: "검사 1",
                11: "제출이 풀리는 검사 1", 12: "일지 1(10-30)", 13: "고친 일지 1 → 고치기 전으로", 14: "지운 일지 1 되살아남",
                15: "일정 10-31 14:00", 16: "일정 1건 취소 → 예정", 17: "외부 결과 1", 18: "확인 권장 알림 1(10-30 10:30)"}
    for number, item in expected.items():
        assert item in line(number), (number, line(number))
    mine, none = lines.index("  담당상담사 <me@school.kr>"), lines.index("  담당 없음")
    assert mine < lines.index(line(4)) < none < lines.index(line(18))   # 지금 맡은 사람으로 묶는다 — 담당 없음은 끝에
    assert lines.index(line(3)) < lines.index(line(1))   # 먼저 볼 학생(담당 풀림)이 '새로 등록'보다 앞
    assert lines.index(next(text for text in lines if text.startswith("  오늘 시작해 제출 전인 검사: 1-5-10 학생10"))) < mine
    other = next(text for text in lines if "학생과 상관없는 것" in text).split(": ", 1)[1].split(", ")
    assert set(other) == {"학생 없는 일정 1", "지운 메모 다시 나타남 1", "새 계정 new@school.kr", "비밀번호가 백업 때 것으로 돌아가는 계정 me@school.kr"}   # 새로 쓴 메모는 복구해도 남는다
    summary = next(text for text in lines if text.startswith("  먼저 볼 학생"))
    assert lines[lines.index(summary) + 1].startswith("  접속기록")   # 4번 묶음의 맨 끝 줄
    for number in (2, 3, 4, 5, 6, 7, 9, 18):
        assert f"1-5-{number:02d} 학생{number:02d}" in summary, number


def test_long_lists_fold_new_students_and_end_with_a_summary(made, capsys):
    """명단 올리기 뒤: '새로 등록'만 있는 학생은 한 줄로 접고, 먼저 볼 학생은 묶음 맨 앞, 맨 끝 요약 줄에.
    백업 뒤에 자살위험, 관심군 표시를 넣은 새 학생은 접지 않는다(명단을 다시 올려도 표시는 돌아오지 않는다)"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        for number in range(1, 8):
            session.add(Student(name=f"새학생{number}", school_year=2026, grade=1, class_no=9, number=number, created_at=datetime(2026, 10, 30, 9),
                                suicide_risk=number == 2, concern_group="priority" if number == 3 else None))
        session.get(Student, 1).suicide_risk = True
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "새로 등록한 학생 5명(다른 기록 없음): 복구하면 명단에서 빠짐" in out and "1-9-01 새학생1" not in out
    assert "1-9-02 새학생2: 새로 등록(복구하면 명단에서 빠짐), 자살위험 표시(백업 뒤 넣음)" in out
    assert "1-9-03 새학생3: 새로 등록(복구하면 명단에서 빠짐), 우선관리군(백업 뒤 넣음)" in out
    assert "  먼저 볼 학생 3명(알림, 위험 표시, 담당, 일정 시각, 동의, 자리, 학적): 1-9-02 새학생2, 1-9-03 새학생3, 2-1-07 강하루" in out


def test_every_column_change_is_listed(made, capsys):
    """같은 줄이면 모든 칸을 견준다 — 일정 시각, 상담 동의, 자리, 이름, 케이스 상태, 일지 날짜, 되살린 일지, 검사 응답이 백업 때로 돌아가는 것도
    학생 줄에 나온다(일정 시각, 동의, 자리는 먼저 볼 것). 바뀐 것이 이것뿐이어도 '없음'이라고 하지 않는다"""
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Student(id=3, name="한이든", school_year=2026, grade=1, class_no=1, number=1, counselor_id=1, created_at=T0))
        session.add(ScheduleItem(id=30, counselor_id=1, student_id=3, kind="student", starts_at=datetime(2026, 11, 5, 10), created_at=T0))
        session.get(SessionNote, 2).discarded_at = datetime(2026, 10, 3)   # 백업 땐 지운 일지
        session.add(AssessmentRun(id=40, student_id=1, assessment_id="phq_a", mode="onscreen", started_at=datetime(2026, 10, 2, 9), responses=[]))
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.get(ScheduleItem, 30).starts_at = datetime(2026, 11, 4, 14)
        haru = session.get(Student, 1)
        haru.class_no, haru.name = 4, "강하루나"
        dam = session.get(Student, 2)
        dam.consent_at, dam.consent_by = date(2026, 10, 30), "guardian"
        session.get(Case, 1).status = "monitoring"
        session.get(SessionNote, 1).held_at = datetime(2026, 10, 2, 11)
        session.get(SessionNote, 2).discarded_at = None   # 되살림
        session.get(AssessmentRun, 40).responses = [{"no": 1, "value": 2}]
    code, out = run(capsys, backup, db_file=db_file)
    line = next(text for text in out.splitlines() if "2-4-07 강하루나:" in text)
    for item in ("자리 2026학년도 2-4-07 → 2026학년도 2-1-07", "이름, 생년월일 → 고치기 전으로", "케이스 모니터링 → 진행 중",
                 "고친 일지 1 → 고치기 전으로", "되살린 일지 1 → 다시 지움", "검사 응답 → 백업 때로 1"):
        assert item in line, (item, line)
    assert "    3-2-12 서도담: 상담 동의 → 기록 없음" in out.splitlines() and "    1-1-01 한이든: 일정 시각 11-04 14:00 → 11-05 10:00" in out.splitlines()
    # 자리, 동의, 일정 시각은 저마다 먼저 볼 것 — 그것만 바뀐 학생도 요약에 든다
    assert code == 0 and "먼저 볼 학생 3명(알림, 위험 표시, 담당, 일정 시각, 동의, 자리, 학적): 1-1-01 한이든, 2-4-07 강하루나, 3-2-12 서도담" in out
    assert "없음(" not in out


def test_seat_of_the_day_is_not_a_hand_edit(made, capsys):
    """일지의 그날의 자리(학년도, 학년, 반, F9-a)는 앱이 쓸 때 채우는 칸 — 백업 뒤 이행, 자리 변경으로 달라져도 '고친 일지'로 세지 않는다"""
    db_file, backup, _ = made
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE session_notes SET school_year = 2026, grade = 2, class_no = 4 WHERE id = 1")
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "4 복구하면 바뀌는 것: 없음" in out and "고친 일지" not in out


def test_enrollment_lines_follow_the_student_lines(made, capsys):
    """학적 이력 (F25-l): 등록과 자리 바뀜으로 생긴 줄은 학생마다의 줄('새로 등록', '자리')이 이미 알리므로 표 이름으로 따로 알리지 않는다.
    손으로 적는 값(재학이 아닌 상태, 날짜)이 달라지면 그 학생의 줄에 적는다 (F25-m): 상태가 달라졌으면 먼저 볼 학생, 날짜만 달라졌으면 그 줄만"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(Student(name="새학생", school_year=2026, grade=1, class_no=9, number=1, created_at=datetime(2026, 10, 30, 9)))
        session.query(Student).filter_by(name="강하루").one().number = 30
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "새로 등록" in out and "자리 " in out
    assert "학적 이력" not in out and "student_enrollments" not in out

    with edit(db_file) as session:
        dam = session.query(Student).filter_by(name="서도담").one()
        line = session.query(StudentEnrollment).filter_by(student_id=dam.id).one()
        line.status, line.ended_on = "transferred", date(2026, 10, 30)
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "3-2-12 서도담: 학적 전출 → 재학" in out and "학적 이력" not in out
    assert any(text.startswith("  먼저 볼 학생") and "3-2-12 서도담" in text for text in out.splitlines())

    with edit(db_file) as session:   # 재학으로 돌리고 날짜만 남긴다(앱의 화면으로는 생기지 않는 모양이지만 달라진 것은 알린다)
        dam = session.query(Student).filter_by(name="서도담").one()
        session.query(StudentEnrollment).filter_by(student_id=dam.id).one().status = "enrolled"
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "3-2-12 서도담: 학적의 날짜 → 고치기 전으로" in out and "학적 전출" not in out


def test_preview_of_an_old_step_backup_leaves_no_plain_copy(made, old_db, tmp_path, capsys):
    """옛 이행 단계의 백업도 미리 보기는 임시 사본으로 올려 보고 지운다 — DB 폴더에 평문 사본이 남지 않는다"""
    db_file, _backup, before = made
    code, out = run(capsys, old_backup(old_db, tmp_path), db_file=db_file)
    assert code == 0 and f"{PLAIN_STEP} → {HEAD}" in out and leftovers(db_file) == [] and business(db_file) == before


# ── 복구 ────────────────────────────────────────────────────

def test_restore_puts_the_backup_back_in_place(made, capsys):
    """--yes: 업무 표가 백업과 같아지고(DB 검사, 서버 시작 검사 통과), 바꾸기 전 DB는 '복구 전' 백업으로 남는다(풀면 백업 뒤에 쓴 일지가 있다).
    지금 DB 파일 안에 쓴다 — 열려 있던 연결도 새 내용을 보고 파일 번호가 같다. restore_db 한 줄, 이어서 할 일, 되돌리기는 미리 보기부터, 잠금을 놓음"""
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(SessionNote(case_id=1, counselor_id=1, held_at=datetime(2026, 10, 30, 10), content=f"백업 뒤 {SECRET}", created_at=datetime(2026, 10, 30, 10)))
    inode = os.stat(db_file).st_ino
    idle = sqlite3.connect(db_file)
    try:
        assert idle.execute("SELECT count(*) FROM session_notes").fetchone() == (3,)
        code, out = restore_yes(capsys, db_file, backup)
        assert code == 0, out
        assert idle.execute("SELECT count(*) FROM session_notes").fetchone() == (2,)   # 열려 있던 연결도 새 내용
    finally:
        idle.close()
    assert os.stat(db_file).st_ino == inode and business(db_file) == before
    assert raw(db_file, "PRAGMA integrity_check") == [("ok",)]
    engine = make_engine(f"sqlite:///{db_file}")
    with engine.connect() as connection:
        startup_check(connection)
    engine.dispose()
    [pre] = pre_restore_files(db_file)
    meta, memory = opened(pre)
    contents = [TYPES["session_notes.content"].process_result_value(value, None) for (value,) in memory.execute("SELECT content FROM session_notes")]
    memory.close()
    assert meta["kind"] == "pre-restore" and f"백업 뒤 {SECRET}" in contents
    [(detail,)] = raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_db'")
    assert detail.startswith(f"명령, {restore._user()}, {backup.name}, 접속기록 ") and detail.endswith(f"복구 전: {pre.name}")
    assert "복구했습니다. 이어서:" in out and "헤더에 '처음 화면으로'" in out and "종료는 선생님만 할 수 있어요" in out
    assert f'app.restore "{pre}"' in out and f'"{pre}" --yes' not in out   # 되돌리기도 미리 보기부터
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)
    assert server_lock.lock_file(db_file).exists() and leftovers(db_file) == []   # 잠금 파일은 지우지 않는다


def test_screen_opened_before_the_restore_cannot_save(made, capsys, monkeypatch):
    """복구 전에 연 화면(처음 받은 복구 표시가 옛 것)이 복구 뒤 다시 쓰인 케이스 번호로 일지를 보내면 409 — 잠금을 풀어 새로 받은 토큰이어도.
    새로 연 화면(표시 없음, 새 표시)은 저장된다. 서버는 켜질 때 마지막 복구 시각을 읽어 응답마다 붙인다"""
    db_file, backup, _ = made
    auth = {"Authorization": f"Bearer {create_access_token(1)}"}
    note = {"held_at": "2026-10-30T15:00:00", "content": "복구 전 화면에서 쓴 일지"}
    with served(db_file, monkeypatch) as client:
        before = client.get("/api/auth/me", headers=auth).headers[restore_mark.HEADER]   # 복구 전에 연 화면이 받은 표시
    assert before == restore_mark.NEVER
    with edit(db_file) as session:   # 백업 뒤 접수 — 케이스 #2(복구하면 사라진다)
        session.get(Student, 2).counselor_id = 1
        session.add(Case(student_id=2, risk_level="watch", status="open", opened_at=datetime(2026, 10, 30, 10)))
    assert restore_yes(capsys, db_file, backup)[0] == 0
    with edit(db_file) as session:   # 복구 뒤 새 접수가 #2를 다시 받는다
        session.get(Student, 2).counselor_id = 1
        session.add(Case(student_id=2, risk_level="crisis", status="open", opened_at=datetime(2026, 10, 30, 14)))
    assert raw(db_file, "SELECT id FROM cases WHERE student_id = 2") == [(2,)]
    [(restored,)] = raw(db_file, "SELECT max(created_at) FROM audit_logs WHERE action = 'restore_db'")
    with served(db_file, monkeypatch) as client:
        stale = client.post("/api/cases/2/notes", json=note, headers={**auth, restore_mark.HEADER: before})
        assert stale.status_code == 409 and "백업 시점으로 복원해" in stale.json()["detail"] and stale.headers[restore_mark.HEADER] == restored
        relogin = {"Authorization": f"Bearer {create_access_token(1)}", restore_mark.HEADER: before}   # 잠금을 풀고 새로 받은 토큰
        assert client.post("/api/cases/2/notes", json=note, headers=relogin).status_code == 409
        assert raw(db_file, "SELECT count(*) FROM session_notes WHERE case_id = 2") == [(0,)]
        assert client.get("/api/auth/me", headers=auth).headers[restore_mark.HEADER] == restored   # 새로 연 화면의 첫 요청은 받고 새 표시를 준다
        assert client.post("/api/cases/2/notes", json=note, headers={**auth, restore_mark.HEADER: restored}).status_code == 201
        assert client.get("/api/health", headers={restore_mark.HEADER: before}).status_code == 409   # /api는 모두


def test_confirmation_code_binds_the_preview(made, capsys):
    """미리 보기 뒤에 기록이 바뀌면(목록 줄이 그대로인 고침도, 서버가 켜진 채 위기 알림) 그 확인 글자의 --yes는 바꾸지 않는다.
    새 명령을 바로 주지 않고 '미리 보기부터 다시'(서버를 다시 켜고 인쇄, 옮겨 적기를 건너뛰지 않게) — 학생 목록을 찍었으니 접속기록에 남긴다.
    새 미리 보기의 글자로는 된다"""
    db_file, backup, before = made
    with edit(db_file) as session:
        session.get(SessionNote, 1).content = "고친 상담"
    old = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        session.get(SessionNote, 1).content = "한 번 더 고친 상담"   # 목록 줄('고친 일지 1 → 고치기 전으로')은 그대로
    code, out = run(capsys, backup, "--yes", old, db_file=db_file)
    assert code == 1 and "미리 보기 뒤에 새로 생기거나 바뀐 기록이 있거나" in out and not re.search(r"--yes [A-Z2-7]{4}", out)
    again = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        session.delete(session.get(Memo, 1))   # 메모는 기록 해시에 들지 않지만 찍힌 줄('지운 메모 다시 나타남')이 바뀐다
    code, out = run(capsys, backup, "--yes", again, db_file=db_file)
    assert code == 1 and "지운 메모 다시 나타남 1" in out
    with edit(db_file) as session:
        session.add(RiskAlert(student_id=2, item_no=9, source="assessment_item", detail="새 알림", created_at=datetime(2026, 10, 30, 13, 55)))
    after = business(db_file)
    checks = raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_check' ORDER BY id")
    code, out = run(capsys, backup, "--yes", old, db_file=db_file)
    assert code == 1 and "3-2-12 서도담: 위기 응답 알림 1(10-30 13:55)" in out and "미리 보기부터 다시" in out
    assert out.rstrip().splitlines()[-1].endswith(f'app.restore "{backup}"') and not re.search(r"--yes [A-Z2-7]{4}", out)
    assert business(db_file) == after and not pre_restore_files(db_file)
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'restore_check' ORDER BY id") == checks + [(f"명령, {restore._user()}, {backup.name}, 확인 글자 다름",)]
    new = confirmed(capsys, db_file, backup)
    assert new != old
    code, out = run(capsys, backup, "--yes", new.lower(), db_file=db_file)   # 소문자로 쳐도 된다
    assert code == 0 and business(db_file) == before


def test_old_migration_step_is_brought_up_to_the_code(made, old_db, tmp_path, capsys):
    """옛 이행 단계(칸 암호화 전)의 백업 → 임시 사본을 alembic으로 올려 복구: 단계가 head, 칸은 암호문(이 키로 풀림), 임시 파일 없음"""
    db_file, _backup, _ = made
    code, out = restore_yes(capsys, db_file, old_backup(old_db, tmp_path))
    assert code == 0 and f"2 이행 단계: {PLAIN_STEP} → {HEAD}" in out
    assert raw(db_file, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    [(token,)] = raw(db_file, "SELECT concern_group FROM students")
    assert token.startswith("enc:v1:") and TYPES["students.concern_group"].process_result_value(token, None) == "priority"
    assert leftovers(db_file) == []


def test_migration_failure_leaves_no_plain_copy(made, old_db, tmp_path, monkeypatch, capsys):
    """이행이 실패해도(미리 보기, 복구 모두) DB 폴더에 평문 임시 사본이 남지 않고 지금 DB는 그대로"""
    db_file, _backup, before = made
    backup = old_backup(old_db, tmp_path)
    monkeypatch.setattr(restores.subprocess, "run", lambda *_args, **_kwargs: subprocess.CompletedProcess([], 1, "", "alembic: 일부러 실패"))
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 1 and "백업의 이행 단계를 올리지 못했습니다. 지금 DB는 그대로입니다." in out and "일부러 실패" in out
    assert leftovers(db_file) == [] and business(db_file) == before
    monkeypatch.undo()

    def broken(_path):
        raise RuntimeError("일부러")

    monkeypatch.setattr(restores, "read_db", broken)
    with pytest.raises(RuntimeError, match="일부러"):
        restore.main([str(backup)], db_file=db_file)
    capsys.readouterr()
    assert leftovers(db_file) == [] and business(db_file) == before


def test_leftover_journal_is_rolled_back_by_the_snapshot(made, capsys):
    """지금 DB에 쓰다 죽은 쓰기의 저널이 남아 있어도 결과는 백업과 정확히 같다(스냅숏이 먼저 되감는다), 저널이 남지 않는다"""
    db_file, backup, before = made
    with closing(sqlite3.connect(db_file)) as con, con:
        con.executemany("INSERT INTO audit_logs (action, target_type, detail) VALUES ('view_case', 'case', ?)", [(f"줄 {n}" * 20,) for n in range(3000)])
    code = ("import os, sqlite3, sys\n"
            "con = sqlite3.connect(sys.argv[1])\n"
            "con.execute('PRAGMA cache_size=1')\n"
            "con.execute('BEGIN')\n"
            "con.execute(\"UPDATE audit_logs SET detail = 'HOT'\")\n"
            "con.execute(\"UPDATE students SET name = 'HOT'\")\n"
            "os._exit(0)\n")
    subprocess.run([sys.executable, "-c", code, str(db_file)], check=True)
    journal = db_file.with_name(db_file.name + "-journal")
    assert journal.exists()
    exit_code, _out = restore_yes(capsys, db_file, backup)
    assert exit_code == 0 and business(db_file) == before and not journal.exists()
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE detail = 'HOT'") == [(0,)]


def test_missing_db_is_made_again_and_a_lone_journal_is_sealed_first(made, capsys):
    """지금 DB가 없으면 백업으로 새로 만든다(복구 전 백업 없음). DB 없이 남은 저널은 보관 파일로 봉한 뒤 지우고 만든다 — 새 DB에 되감기지 않게"""
    db_file, backup, before = made
    hot = db_file.parent / "other" / "school.db"   # 다른 DB(학생 이름이 다르다) — 그 저널이 새 DB에 되감기면 표가 섞여 드러난다
    hot.parent.mkdir()
    hot.write_bytes(db_file.read_bytes())
    with closing(sqlite3.connect(hot)) as con, con:
        con.execute("UPDATE students SET name = '다른DB'")
    db_file.unlink()
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and "5 복구 전 백업: 없음" in out and business(db_file) == before and not pre_restore_files(db_file)
    if os.name != "nt":
        assert oct(db_file.stat().st_mode & 0o777) == "0o600"
    code = ("import os, sqlite3, sys\n"   # 진짜 남은 저널(쓰다 죽은 쓰기)을 만들고 DB만 지운다 — 남긴 채 새 DB를 만들면 그 저널이 새 DB에 되감긴다
            "con = sqlite3.connect(sys.argv[1])\n"
            "con.execute('PRAGMA cache_size=1')\n"
            "con.execute('BEGIN')\n"
            "con.execute(\"UPDATE students SET name = 'HOT'\")\n"
            "con.execute(\"UPDATE audit_logs SET detail = 'HOT'\")\n"
            "con.executemany('INSERT INTO audit_logs (action, target_type, detail) VALUES (?, ?, ?)', [('x', 'db', 'y' * 190)] * 2000)\n"
            "os._exit(0)\n")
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
    assert meta["kind"] == restores.RAW_KIND and meta["parts"] == [[journal.name, size]]
    assert not journal.exists() and business(db_file) == before and raw(db_file, "PRAGMA integrity_check") == [("ok",)]


def test_empty_db_file_is_filled(made, capsys):
    db_file, backup, before = made
    db_file.write_bytes(b"")
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and "5 복구 전 백업: 없음" in out and business(db_file) == before


def test_index_damaged_db_offers_a_reindex_and_keeps_an_undoable_copy(made, capsys, caplog):
    """색인만 상한 지금 DB: 미리 보기가 학생별 줄과 함께 '색인만 상했습니다' + 색인 다시 만들기 명령을 보여 준다.
    그래도 복구하면 색인을 다시 만든 사본이 '복구 전' 백업이 되어 되돌릴 수 있다, 접속기록도 옮긴다"""
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="위기", created_at=datetime(2026, 10, 30, 10, 12)))
        session.add(AuditLog(counselor_id=1, action="view_case", target_type="case", target_id=1, detail="상한 날", created_at=datetime(2026, 10, 30, 10, 20)))
    index_damaged(db_file)
    caplog.clear()   # 위 도우미의 DB 검사가 남긴 경고는 빼고
    with caplog.at_level(logging.WARNING):
        code, out = run(capsys, backup, db_file=db_file)
    assert "DB 검사에서 문제" not in caplog.text   # 서버 기록(경고)은 명령 출력 사이에 끼지 않는다 — 명령이 제 문장으로 알린다
    assert logging.getLogger("uvicorn.error").disabled is False   # 끝나면 되돌린다
    assert code == 0 and "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in out and "3-2-12 서도담: 케이스 접수" in out
    assert "지금 DB는 색인만 상했습니다" in out and "색인 다시 만들기가 실패했을 때만 복구하세요" in out and "되돌릴 수 없습니다" not in out
    assert out.rstrip().splitlines()[-1].endswith("app.restore --reindex")   # 끝 줄은 복구가 아니라 색인 다시 만들기
    code, out = run(capsys, db_file=db_file)
    assert "지금 DB: 색인만 상했습니다" in out and "app.restore --reindex" in out.splitlines()[2]
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and "5 복구 전 백업(색인을 다시 만든 사본)" in out and business(db_file) == before
    [pre] = pre_restore_files(db_file)
    meta, memory = opened(pre)
    assert meta["kind"] == "pre-restore" and memory.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    memory.close()
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE detail LIKE '복구 전 기록%상한 날'") == [("복구 전 기록: 상한 날",)]
    code, out = run(capsys, pre, db_file=db_file)   # 되돌릴 수 있다 — 되돌리면 다시 나타나는 것을 보여 준다
    assert code == 0 and "2-1-07 강하루: 다시 나타남(알림 1)" in out and "3-2-12 서도담: 다시 나타남(케이스 1)" in out


def test_reindex_fixes_an_index_only_damage(made, capsys):
    """--reindex: 색인만 상한 DB를 복구하지 않고 고친다 — 줄은 그대로(백업 뒤 기록을 잃지 않음), 고치기 전 바이트는 보관 파일로, reindex_db 한 줄"""
    db_file, _backup, _ = made
    index_damaged(db_file)
    damaged = db_file.read_bytes()
    rows = business(db_file)
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 0 and "고쳤습니다" in out and "14일 뒤 지움" in out and business(db_file) == rows and raw(db_file, "PRAGMA integrity_check") == [("ok",)]
    [evidence] = pre_restore_files(db_file)
    meta, data = backup_format.open_sealed(evidence.read_bytes())
    assert meta["kind"] == backups.REINDEX_KIND and data == damaged
    assert raw(db_file, "SELECT detail FROM audit_logs WHERE action = 'reindex_db'") == [(f"명령, {restore._user()}, 색인 다시 만듦, 보관: {evidence.name}",)]
    code, out = run(capsys, evidence, db_file=db_file)
    assert code == 1 and "보관 파일입니다" in out   # 복구에 쓰지 않는다
    folder = backups.folder_for(db_file)
    backups.prune(folder, "school", now_kst())
    assert evidence.exists()
    backups.prune(folder, "school", now_kst() + timedelta(days=15))   # 잃은 기록이 없으니 날마다의 백업처럼 14일 뒤 정리
    assert not evidence.exists()
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 0 and "고칠 것이 없습니다" in out
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_reindex_refuses_other_damage_and_duplicates(made, capsys):
    """색인만이 아닌 손상, 같은 값이 둘인 색인 → 고치지 못한다고 말하고 DB는 그대로(복구하라는 안내)"""
    db_file, _backup, _ = made
    index_damaged(db_file, duplicate=True)
    before = db_file.read_bytes()
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1 and "색인을 다시 만들지 못했습니다(UNIQUE constraint failed: cases.student_id)" in out and "백업으로 복구하세요" in out
    assert db_file.read_bytes() == before and not pre_restore_files(db_file)   # 바꾸지 못했으면 보관 파일도 남기지 않는다
    page_damaged(db_file, "audit_logs")
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1 and "색인만 상한 것이 아니어서" in out


def test_reindex_says_what_is_wrong_for_each_state(made, capsys):
    """--reindex: DB가 없으면 잠금 파일을 만들기 전에 멈추고 경로를 확인하라고, 다른 키면 키를 되돌리라고 — 상태마다 할 일"""
    db_file, _backup, _ = made
    missing = db_file.with_name("nothere.db")
    code, out = run(capsys, "--reindex", db_file=missing)
    assert code == 1 and "파일이 없습니다" in out and not server_lock.lock_file(missing).exists()
    other = crypto.derive_key(os.urandom(32), b"ieumnote/field/v1")
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE students SET concern_group = ? WHERE id = 1", (crypto.encrypt(b'"general"', "students.concern_group", key=other),))
        con.execute("UPDATE cases SET risk_level = ? WHERE id = 1", (crypto.encrypt(b'"watch"', "cases.risk_level", key=other),))
    code, out = run(capsys, "--reindex", db_file=db_file)
    assert code == 1 and "예전 키를 되돌려 넣으면" in out and "색인만 상한 것이 아니어서" not in out


@pytest.mark.parametrize("table", ["session_notes", "memos"])   # memos: 색인이 없어 색인을 다시 만들어도 DB 검사를 통과하지 못하는 표
def test_page_damaged_db_is_compared_table_by_table_and_restored(made, capsys, table):
    """한 표의 페이지가 상한 지금 DB: 읽히는 표로 학생별 줄을 보이고 못 읽은 표를 알린다. 복구하면 상한 바이트를 보관 파일로(되돌릴 수 없음) 남기고
    읽히는 접속기록은 옮긴다. 순번은 지금 DB 이상"""
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="위기", created_at=datetime(2026, 10, 30, 10, 12)))
        session.add(AssessmentRun(student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, 9)))
        session.add(AuditLog(counselor_id=1, action="view_case", target_type="case", target_id=1, detail="상한 날", created_at=datetime(2026, 10, 30, 10, 20)))
    [(lost,)] = raw(db_file, "SELECT max(id) FROM assessment_runs")
    page_damaged(db_file, table)
    damaged = db_file.read_bytes()
    name = restore_changes.TABLE_NAME[table]
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12), 검사 1" in out and f"지금 DB에서 읽지 못해 견주지 못한 표: {name}" in out
    assert "이 복구는 되돌릴 수 없습니다" in out   # 미리 보기에서 안다(색인을 다시 만들어도 고쳐지지 않는 손상)
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and "되돌릴 수 없습니다" in out and business(db_file) == before
    assert ("홈 메모: 지금 DB에서 읽지 못해 옮기지 못함" in out) == (table == "memos")
    for counselor in (1, 2):   # 못 읽은 표는 모든 상담사에게 — 그 뒤에 적은 것을 다시 적게
        assert any(f"지금 DB의 {name} 표를 읽지 못했습니다" in memo for memo in memo_texts(db_file, counselor)), counselor
    [evidence] = pre_restore_files(db_file)
    meta, data = backup_format.open_sealed(evidence.read_bytes())
    assert meta["kind"] == restores.RAW_KIND and data == damaged
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE detail = '복구 전 기록: 상한 날'") == [(1,)]
    assert raw(db_file, "SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")[0][0] >= lost
    code, out = run(capsys, evidence, db_file=db_file)
    assert code == 1 and "보관 파일입니다" in out


def test_stale_temp_files_are_removed_and_leftovers_reported(made, capsys):
    """죽은 복구가 남긴 임시 파일(평문 DB 사본)은 한 시간이 넘었으면 다음 명령이 지운다(도는 중일 수 있는 새것은 둔다). 지우지 못한 것은 끝에 한 줄씩 알린다"""
    db_file, backup, _ = made
    stale, fresh = db_file.with_name("school-복구중-99998.db"), db_file.with_name("school-복구중-99999.db")
    for path in (stale, fresh):
        path.write_bytes(b"plain")
    old = datetime.now().timestamp() - 7200
    os.utime(stale, (old, old))
    restores.left_behind.append(db_file.with_name("school-복구중-1.db"))   # 지우지 못한 것이 있었다고 치고
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and not stale.exists() and fresh.exists() and "평문 임시 파일을 지우지 못했습니다" in out and "school-복구중-1.db" in out
    assert restores.left_behind == [] and f'다른 복구 창이 남긴 임시 DB 사본(평문): "{fresh}"' in out
    code, out = run(capsys, db_file=db_file)   # 목록도 알린다
    assert f'임시 DB 사본(평문): "{fresh}"' in out
    fresh.unlink()


def test_server_start_reports_leftover_temp_copies(made, monkeypatch, caplog):
    """서버가 켜질 때도 죽은 복구가 남긴 평문 DB 사본을 서버 기록에 한 줄씩"""
    db_file, _backup, _ = made
    left = db_file.with_name("school-복구중-99999.db")
    left.write_bytes(b"plain")
    with served(db_file, monkeypatch) as client:
        assert client.get("/api/health").status_code == 200
    assert "지난 복구가 남긴 임시 DB 사본(평문)" in caplog.text and str(left) in caplog.text
    left.unlink()


@pytest.mark.parametrize("table", ["students", "counselors"])
def test_unreadable_student_or_counselor_table_uses_the_backup(made, capsys, table):
    """학생 명단, 상담사 계정 표가 상한 지금 DB: 자리, 이름, 담당은 백업 때 것으로 찾아 학생별 줄, 요약, 메모를 남긴다 —
    읽히는 위기 알림이 이름 없이 사라지지 않게. 접속기록, 알림 확인도 백업의 계정으로 맞춰 옮긴다"""
    db_file, backup, before = made
    with edit(db_file) as session:
        session.add(RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="위기", created_at=datetime(2026, 10, 30, 10, 12)))
        session.add(AuditLog(counselor_id=1, action="view_case", target_type="case", target_id=1, detail="상한 날", created_at=datetime(2026, 10, 30, 10, 20)))
        alert = session.get(RiskAlert, 1)
        alert.acknowledged_by, alert.acknowledged_at = 1, datetime(2026, 10, 30, 10, 15)
    page_damaged(db_file, table)
    code, out = run(capsys, backup, db_file=db_file)
    said = "학생 명단 표를 읽지 못해" if table == "students" else "상담사 계정 표를 읽지 못해"
    assert code == 0 and said in out and "2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in out and "먼저 볼 학생 1명" in out
    assert "  담당상담사 <me@school.kr>" in out.splitlines()   # 지금 맡은 상담사로 묶는다(담당 없음이 아니라)
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and business(db_file) == {**before, "risk_alerts": business(db_file)["risk_alerts"]} and "알림 확인 1건은 그대로" in out
    assert raw(db_file, "SELECT counselor_id, detail FROM audit_logs WHERE detail = '복구 전 기록: 상한 날'") == [(1, "복구 전 기록: 상한 날")]
    assert raw(db_file, "SELECT acknowledged_by FROM risk_alerts WHERE id = 1") == [(1,)]
    assert any("2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in memo for memo in memo_texts(db_file, 1))


def test_unreadable_db_is_sealed_whole_and_replaced(made, capsys):
    """머리가 상해 열리지 않는 지금 DB: 견주지 못한다고 말하고, 복구하면 바이트 그대로 보관한 뒤 새 파일로 바꾼다. 순번은 크게 띄운다(지금 DB의 순번을 모른다)"""
    db_file, backup, before = made
    data = bytearray(db_file.read_bytes())
    data[:100] = b"\x00" * 100
    db_file.write_bytes(bytes(data))
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "견주지 못했습니다. 지금 DB가 열리지 않습니다" in out
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and business(db_file) == before and "되돌릴 수 없습니다" in out
    [evidence] = pre_restore_files(db_file)
    assert backup_format.open_sealed(evidence.read_bytes())[1] == bytes(data)
    [(seq,)] = raw(db_file, "SELECT seq FROM sqlite_sequence WHERE name = 'assessment_runs'")
    assert seq >= restores.SEQ_GAP


# ── 멈추는 길 ────────────────────────────────────────────────

def test_restore_waits_for_the_server_to_be_stopped(made, capsys):
    """서버가 켜져 있으면(서버 잠금) --yes는 아무것도 바꾸지 않는다 — 쥔 쪽(서버, PID)과 끄는 법을 말한다"""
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
    assert code == 1 and f"서버가 켜져 있거나 다른 복구가 도는 중입니다(서버 PID {os.getpid()}" in out and f"Stop-Process -Id {os.getpid()}" in out
    assert db_file.read_bytes() == after and not pre_restore_files(db_file)


def test_lock_note_names_the_reload_watcher(made, monkeypatch, capsys):
    """uvicorn --reload로 켠 서버면 잠금 줄에 감시 프로세스도 적고, 창 없이 끄는 안내는 감시 쪽부터(taskkill /T) —
    일하는 프로세스만 끄면 감시 프로세스가 포트를 쥔 채 남아 다시 켠 서버에 아무도 닿지 못한다"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    with monkeypatch.context() as patched:
        patched.setattr(server_lock.multiprocessing, "parent_process", lambda: types.SimpleNamespace(pid=4321))
        lock = server_lock.hold(db_file)
    try:
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    finally:
        server_lock.release(lock)
    assert code == 1 and f"(서버 PID {os.getpid()}(감시 PID 4321), " in out and "taskkill /PID 4321 /T /F" in out and "Stop-Process" not in out


def test_restore_refuses_without_a_lock_file(made, monkeypatch, capsys):
    """잠금 파일을 만들 수 없으면(권한) 복구는 멈춘다 — 서버와 달리 경고 뒤 계속하지 않는다"""
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(server_lock, "hold", lambda *_args, **_kwargs: None)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 1 and "서버 잠금 파일을 열 수 없어 바꾸지 않았습니다" in out and business(db_file) == before
    assert f'"{server_lock.lock_file(db_file)}"' in out and "이 파일을 지우고" in out and "담당자에게" not in out


def test_bad_backup_files_are_refused(made, tmp_path, capsys):
    """다른 키, 바뀐, 잘린, 이음노트 백업이 아닌, 없는 파일, 그리고 봉투는 멀쩡한데 안의 DB가 상한 백업 → 1, DB 그대로"""
    db_file, backup, before = made
    blob = backup.read_bytes()
    cases = {"다른 키로 만든 백업입니다": blob[:10] + bytes(8) + blob[18:],
             "백업 파일이 손상됐습니다": blob[:-40] + bytes([blob[-40] ^ 1]) + blob[-39:],
             "끝까지 쓰이지 않았거나": blob[:-10],
             "이음노트 백업 파일이 아닙니다": b"hello"}
    for index, (message, data) in enumerate(cases.items()):
        bad = tmp_path / f"bad{index}.inbak"
        bad.write_bytes(data)
        code, out = run(capsys, bad, db_file=db_file)
        assert code == 1 and message in out, message
    code, out = run(capsys, tmp_path / "없는파일.inbak", db_file=db_file)
    assert code == 1 and "백업 파일이 없습니다" in out
    copy = tmp_path / "src" / "copy.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(db_file.read_bytes())
    index_damaged(copy)
    code, out = run(capsys, sealed(copy, tmp_path / "damaged.inbak"), db_file=db_file)
    assert code == 1 and "백업 안의 DB에 이상이 있습니다" in out
    assert business(db_file) == before and not pre_restore_files(db_file)


def test_backup_with_a_value_this_key_cannot_open(made, capsys):
    """칸 하나가 다른 키로 든 DB의 백업(백업은 만들어진다) → 복구 거절, 어느 칸 몇 개인지만(값은 찍지 않음)"""
    db_file, _backup, _ = made
    foreign = crypto.encrypt("남의 키".encode(), "session_notes.content", key=crypto.derive_key(os.urandom(32), b"ieumnote/field/v1"))
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE session_notes SET content = ? WHERE id = 1", (foreign,))
    bad = backups.run(db_file, "manual")
    before = business(db_file)
    code, out = run(capsys, bad, db_file=db_file)
    assert code == 1 and "session_notes.content 1개" in out and "남의 키" not in out
    assert business(db_file) == before


def test_unknown_or_missing_step_is_refused(made, tmp_path, capsys):
    """지금 코드가 모르는 이행 단계(더 새 판이 만든 백업), 단계 없음 → 거절, 문장에 그 단계"""
    db_file, _backup, before = made
    copy = tmp_path / "src" / "copy.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(db_file.read_bytes())
    stamp(copy, "f0e9d8c7b6a5")
    code, out = run(capsys, sealed(copy, tmp_path / "newer.inbak"), db_file=db_file)
    assert code == 1 and "모르는 이행 단계(f0e9d8c7b6a5)" in out
    with closing(sqlite3.connect(copy)) as con, con:
        con.execute("DROP TABLE alembic_version")
    code, out = run(capsys, sealed(copy, tmp_path / "none.inbak"), db_file=db_file)
    assert code == 1 and "이행 단계가 없습니다" in out and "다른 백업을 고르세요" in out
    assert business(db_file) == before


def no_usb(monkeypatch, db_file):
    monkeypatch.setattr(backups, "BACKUP_DIR", str(db_file.parent / "없는USB" / "이음노트백업"))


def full_disk(monkeypatch, _db_file):
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _folder: backups.shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000))


def bad_write(monkeypatch, _db_file):
    real = backups._write_file

    def flipped(path, blob):
        real(path, blob[:-1] + bytes([blob[-1] ^ 1]))

    monkeypatch.setattr(backups, "_write_file", flipped)


@pytest.mark.parametrize("trouble, said", [(no_usb, "백업 폴더가 보이지 않습니다"), (full_disk, "디스크 공간이 모자랍니다"), (bad_write, "쓴 파일을 다시 열어 보지 못했습니다")])
@pytest.mark.parametrize("damaged", [False, True])
def test_no_pre_restore_copy_no_restore(made, monkeypatch, capsys, trouble, said, damaged):
    """복구 전 백업(또는 상한 DB 보관 파일)을 만들지 못하면 바꾸지 않는다 — USB 없음, 디스크, 쓰기. 지금 DB(와 그 바이트) 그대로, 잠금을 놓는다.
    문장은 명령용(상담사 화면의 '지금 백업', '담당자에게'가 아니다)"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(SessionNote(case_id=1, counselor_id=1, held_at=datetime(2026, 10, 30, 10), content="오늘 위기 상담", created_at=datetime(2026, 10, 30, 10)))
    if damaged:
        page_damaged(db_file, "memos")
    code_text = confirmed(capsys, db_file, backup)
    before = db_file.read_bytes()
    trouble(monkeypatch, db_file)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 1 and "복구 전 백업을 만들지 못해 바꾸지 않았습니다" in out and said in out, out
    assert "지금 백업" not in out and "담당자에게" not in out
    assert db_file.read_bytes() == before and not pre_restore_files(db_file)
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_preview_without_a_backup_folder_gives_no_restore_command(made, monkeypatch, capsys):
    """백업 폴더(USB)에 문제가 있으면 미리 보기가 먼저 알린다 — 복구 전 백업을 둘 곳이 없으니 --yes 명령을 주지 않는다(서버를 끈 뒤에야 알지 않게)"""
    db_file, backup, _ = made
    no_usb(monkeypatch, db_file)
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 1 and "백업 폴더가 보이지 않습니다" in out and "지금은 복구할 수 없습니다" in out and "--yes" not in out


def test_other_key_db_is_not_replaced(made, monkeypatch, capsys):
    """지금 DB가 이 DATA_KEY로 열리지 않으면(대개 .env의 키가 바뀐 것) 미리 보기는 그 말을 하고, --yes는 바꾸지 않는다"""
    db_file, backup, _ = made
    other = crypto.derive_key(os.urandom(32), b"ieumnote/field/v1")
    with closing(sqlite3.connect(db_file)) as con, con:
        con.execute("UPDATE students SET concern_group = ? WHERE id = 1", (crypto.encrypt(b'"general"', "students.concern_group", key=other),))
        con.execute("UPDATE cases SET risk_level = ? WHERE id = 1", (crypto.encrypt(b'"watch"', "cases.risk_level", key=other),))
    before = db_file.read_bytes()
    code, out = run(capsys, backup, db_file=db_file)
    assert code == 0 and "예전 키를 되돌려 넣는 것이 먼저입니다" in out and "--yes" not in out.split("미리 보기만 했습니다")[1]   # 복구 명령을 내주지 않는다
    monkeypatch.setattr(restore, "confirm_code", lambda *_args: "AAAA")   # 확인 글자를 넘어서도
    code, out = run(capsys, backup, "--yes", "AAAA", db_file=db_file)
    assert code == 1 and "지금 DB가 이 DATA_KEY로 열리지 않습니다" in out
    assert db_file.read_bytes() == before and not pre_restore_files(db_file)


def test_busy_db_is_not_compared_or_replaced(made, monkeypatch, capsys):
    """다른 프로그램이 지금 DB를 쥐고 있으면 미리 보기는 견주지 못한다고 말하고, --yes는 바꾸지 않는다"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(backups, "DEADLINE_SECONDS", 0.3)
    holder = sqlite3.connect(db_file, timeout=0.1)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        code, out = run(capsys, backup, db_file=db_file)
        assert code == 0 and "견주지 못했습니다. 다른 프로그램이 지금 DB를 쓰고 있어" in out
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
    assert code == 1 and business(db_file) == before


def test_lock_is_held_through_the_swap(made, monkeypatch, capsys):
    """복구는 바꿔 넣는 그 순간까지 서버 잠금을 쥐고 있다 — 그사이 켠 서버는 '복구 중'으로 서지 않는다(잡았다 바로 놓지 않는다)"""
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
    assert code == 0 and seen == [True]


def test_failure_right_before_the_swap_changes_nothing(made, monkeypatch, capsys):
    """바꿔 넣기 직전에 무엇이 잘못돼도 지금 DB는 그대로, 임시 파일 없음, 잠금을 놓는다"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    after = business(db_file)

    def broken(*_args):
        raise RuntimeError("일부러")

    monkeypatch.setattr(restores, "swap_in_place", broken)
    with pytest.raises(RuntimeError, match="일부러"):
        restore.main([str(backup), "--yes", code_text], db_file=db_file)
    capsys.readouterr()
    assert business(db_file) == after and leftovers(db_file) == []
    lock = server_lock.hold(db_file)
    assert lock is not None
    server_lock.release(lock)


def test_another_program_reading_the_db_stops_the_swap(made, monkeypatch, capsys):
    """다른 프로그램(DB 보기 프로그램 등)이 읽는 중이면 마감까지 기다리다 그만둔다 — 지금 DB는 그대로, 닫은 뒤 같은 명령은 된다"""
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    after = business(db_file)
    monkeypatch.setattr(restores, "SWAP_SECONDS", 0.3)
    reader = sqlite3.connect(db_file, check_same_thread=False)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM students").fetchone()
    release = threading.Timer(5, reader.rollback)   # 마감이 없으면 5초 뒤 놓을 때까지 기다렸다 바꾼다 — 그러면 멈추지 않고 실패한다
    release.start()
    started = datetime.now()
    try:
        code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    finally:
        release.cancel()
        release.join()
        reader.close()
    assert code == 1 and "다른 프로그램이 DB를 열고 있습니다" in out and datetime.now() - started < timedelta(seconds=8)
    assert business(db_file) == after and not pre_restore_files(db_file)   # 바꾸지 못했으면 복구 전 파일도 쌓지 않는다
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0 and business(db_file) == before


def test_swap_that_finishes_after_the_deadline_is_kept(made, monkeypatch, capsys):
    """다 쓴 단계에서 마감을 넘겨도(다른 프로그램이 마감 즈음에 놓은 날) 멈추지 않는다 — 이미 바뀐 DB를 '그대로'라고 하며 복구 전 파일을 지우지 않게"""
    db_file, backup, before = made
    code_text = confirmed(capsys, db_file, backup)
    monkeypatch.setattr(restores, "SWAP_SECONDS", -1)   # 첫 단계부터 마감이 지났다
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0 and "복구했습니다" in out and business(db_file) == before and len(pre_restore_files(db_file)) == 1


def test_untouched_claim_is_checked_before_dropping_the_copy(made, monkeypatch, capsys):
    """'바꾸기 전에 멈췄다'는데 지금 DB가 바뀌어 있으면 복구 전 파일을 지우지 않는다 — 백업 뒤 기록의 하나뿐인 사본"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    real = restores.swap_in_place

    def finished_then_stopped(new, path):
        real(new, path)
        raise restores.Untouched("일부러")

    monkeypatch.setattr(restores, "swap_in_place", finished_then_stopped)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    [pre] = pre_restore_files(db_file)
    assert code == 1 and f'복구 전 백업은 남겨 두었습니다: "{pre}"' in out and "미리 보기부터 다시" in out


def test_failed_check_after_the_swap_points_to_the_undo(made, monkeypatch, capsys):
    """바꾼 뒤 다시 검사가 실패하면 끝 코드 1과 되돌리기(복구 전 파일의 미리 보기) 명령"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)

    def refuse(_connection):
        raise RuntimeError("일부러 서지 않음")

    monkeypatch.setattr("app.check_encryption.startup_check", refuse)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    [pre] = pre_restore_files(db_file)
    assert code == 1 and "서버 시작 검사를 통과하지 못했습니다: 일부러 서지 않음" in out and f'app.restore "{pre}"' in out


def test_backup_of_another_db_name_is_flagged(made, tmp_path, capsys):
    db_file, _backup, _ = made
    code, out = run(capsys, sealed(db_file, tmp_path / "bulk.inbak", db="bulk.db"), db_file=db_file)
    assert code == 0 and "이 백업은 다른 DB(bulk.db)에서 만든 것입니다" in out


# ── 사람이 한 일은 되돌리지 않는다 ─────────────────────────────

def test_audit_rows_after_the_backup_are_carried_once(made, capsys):
    """백업 뒤 접속기록은 지우지 않고 '복구 전 기록'으로 옮겨 붙인다(결정 47) — 백업 뒤 만든 계정의 줄은 누구를 비우고 이메일을,
    복구로 사라진 케이스를 가리키던 줄은 대상을 비운다. 같은 초, 같은 행동의 두 줄도 하나씩. 200자에 맞춰 자른다.
    되돌리기 뒤에도 같은 줄이 두 번 없고, 되돌리기 사이에 다른 것이 받은 번호를 가리키는 줄은 대상을 비운다"""
    db_file, backup, _ = made
    long_detail = "가" * 195
    at = datetime(2026, 10, 30, 9, 5)
    with edit(db_file) as session:
        new_case = Case(student_id=2, risk_level="none", status="open", opened_at=datetime(2026, 10, 30, 9))
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=at)
        session.add_all([new_case, newcomer])
        session.flush()
        session.add_all([AuditLog(counselor_id=1, action="view_case", target_type="case", target_id=1, detail="옛 케이스", created_at=at),
                         AuditLog(counselor_id=1, action="open_case", target_type="case", target_id=new_case.id, created_at=at),
                         AuditLog(counselor_id=newcomer.id, action="login", target_type="counselor", target_id=newcomer.id, created_at=at),
                         AuditLog(counselor_id=1, action="view_student", target_type="student", target_id=1, created_at=at),
                         AuditLog(counselor_id=1, action="view_student", target_type="student", target_id=2, created_at=at),   # 같은 초, 같은 행동, 대상만 다름
                         AuditLog(counselor_id=1, action="list_students", target_type="counselor", target_id=1, detail=long_detail, created_at=at)])
        lost_case, newcomer_id = new_case.id, newcomer.id
    code, _out = restore_yes(capsys, db_file, backup)
    assert code == 0
    rows = raw(db_file, "SELECT counselor_id, action, target_type, target_id, detail FROM audit_logs ORDER BY id")
    assert (1, "view_case", "case", 1, "복구 전 기록: 옛 케이스") in rows
    assert (1, "open_case", "case", None, f"복구 전 기록(case #{lost_case} 없음)") in rows
    assert (None, "login", "counselor", None, f"복구 전 기록(계정 new@school.kr, counselor #{newcomer_id} 없음)") in rows
    assert sorted(row[3] for row in rows if row[1] == "view_student") == [1, 2]
    [cut] = [row for row in rows if row[1] == "list_students"]
    assert len(cut[4]) <= 200 and cut[4].startswith("복구 전 기록: 가") and cut[4].endswith("…")
    assert any(row[1] == "backup" and row[4].startswith("복구 전 기록: 수동, ") for row in rows)   # 백업 파일엔 제 백업 줄이 없다(뜬 뒤에 남겼다)
    [pre] = pre_restore_files(db_file)
    with edit(db_file) as session:   # 복구 뒤 새 케이스가 사라진 케이스의 번호를 받는다
        reused = Case(student_id=2, risk_level="none", status="open", opened_at=datetime(2026, 10, 30, 15))
        session.add(reused)
        session.flush()
        assert reused.id == lost_case
        session.add(AuditLog(counselor_id=1, action="view_case", target_type="case", target_id=reused.id, detail="새 케이스", created_at=datetime(2026, 10, 30, 15, 1)))
    code, _out = restore_yes(capsys, db_file, pre)
    assert code == 0
    rows = raw(db_file, "SELECT action, target_id, detail FROM audit_logs ORDER BY id")
    for action in ("open_case", "login", "list_students"):
        assert sum(1 for row in rows if row[0] == action) == 1, action
    assert sum(1 for row in rows if row[0] == "view_student") == 2
    assert [row for row in rows if row[0] == "list_students"] == [("list_students", 1, long_detail)]   # 원래 줄 그대로(복구 전 파일에 있던 것)
    assert ("view_case", None, f"복구 전 기록(case #{lost_case} 없음): 새 케이스") in rows   # 복구 전 파일의 같은 번호는 다른 케이스
    assert sum(1 for row in rows if row[0] == "restore_db") == 2


def test_identical_audit_rows_are_matched_by_count(made, capsys):
    """같은 시각, 행동, 대상 종류, 접속지, detail인 줄이 백업 전에 하나, 뒤에 하나 있으면 뒤의 하나만 옮긴다(있는 것을 지우지도 두 번 붙이지도 않는다)"""
    db_file, _backup, _ = made
    at = datetime(2026, 10, 30, 9, 0)
    with edit(db_file) as session:
        session.add(AuditLog(counselor_id=1, action="list_students", target_type="counselor", target_id=1, created_at=at))
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.add(AuditLog(counselor_id=1, action="list_students", target_type="counselor", target_id=1, created_at=at))
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert raw(db_file, "SELECT count(*) FROM audit_logs WHERE action = 'list_students'") == [(2,)]


def test_undo_preview_sees_alerts_whose_numbers_were_reused(made, capsys):
    """복구 → 다른 학생에게 새 위기 알림(사라진 알림의 번호를 받는다) → 되돌리기 미리 보기에 그 학생의 '알림 1'이 나온다(번호만이 아니라 시각으로 가른다)"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        lost = RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="잃을 알림", created_at=datetime(2026, 10, 30, 10))
        session.add(lost)
        session.flush()
        lost_id = lost.id
    assert restore_yes(capsys, db_file, backup)[0] == 0
    [pre] = pre_restore_files(db_file)
    with edit(db_file) as session:
        reused = RiskAlert(student_id=2, item_no=9, source="assessment_item", detail="새 알림", created_at=datetime(2026, 10, 30, 14, 30))
        session.add(reused)
        session.flush()
        assert reused.id == lost_id
    code, out = run(capsys, pre, db_file=db_file)
    assert code == 0 and "3-2-12 서도담: 위기 응답 알림 1(10-30 14:30)" in out and "2-1-07 강하루: 다시 나타남(알림 1)" in out
    assert "인쇄하거나 옮겨 적으세요" in out   # 서도담의 새 알림은 사라진다


def test_undo_puts_memos_back_without_doubles(made, capsys):
    """되돌리기(복구 전 파일로 다시 복구): 메모 번호를 다시 쓴 날도 같은 메모가 두 번 생기지 않고, 되돌리는 복구가 남긴 '되돌아간 기록' 메모는
    옮기지 않는다(기록이 돌아온다). 되돌리기로 다시 나타나기만 한 학생은 '다시 나타난 기록, 겹친 것을 지우세요'"""
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Memo(id=2, counselor_id=1, content="지울 메모", created_at=datetime(2026, 10, 1, 10)))
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.delete(session.get(Memo, 2))
    with edit(db_file) as session:
        session.add(Memo(id=2, counselor_id=1, content="보호자에게 내일 전화", created_at=datetime(2026, 10, 30, 8)))   # 지운 번호를 다시 씀
        session.add(RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="위기", created_at=datetime(2026, 10, 30, 10, 12)))
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert any(memo.startswith("복구(") and "로 되돌아간 기록, 2-1-07 강하루" in memo for memo in memo_texts(db_file))
    [pre] = pre_restore_files(db_file)
    code, out = run(capsys, pre, db_file=db_file)
    assert code == 0 and "인쇄하거나 옮겨 적으세요" not in out   # 되돌리기는 잃는 것이 없다
    code, out = restore_yes(capsys, db_file, pre)
    assert code == 0 and "되돌리기라 앞선 복구가 남긴 메모 1줄은 옮기지 않음" in out
    texts = memo_texts(db_file)
    assert texts.count("보호자에게 내일 전화") == 1 and not any("로 되돌아간 기록" in memo for memo in texts)
    assert any("로 다시 나타난 기록, 2-1-07 강하루: 다시 나타남(알림 1). 복구 뒤에 다시 적었다면 겹친 것을 지우세요." in memo for memo in texts)


def test_upgraded_copy_is_secure_too(made):
    """옛 이행 단계를 올린 사본(read_db)도 secure_delete를 켠 채 돌려준다 — 그 위에서 메모, 접속기록을 고친다"""
    db_file, _backup, _ = made
    copy = restores.read_db(db_file)
    try:
        assert copy.execute("PRAGMA secure_delete").fetchone() == (1,)
    finally:
        copy.close()


def test_restored_file_keeps_no_old_memo_text(made, capsys):
    """복구가 메모리에서 고친 줄(백업 뒤에 고친 메모)의 옛 암호문이 바꿔 넣은 DB 파일에 남지 않는다 — 앱 연결과 같은 secure_delete"""
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Memo(id=7, counselor_id=1, content="가" * 600, created_at=datetime(2026, 10, 1, 11)))
    backup = backups.run(db_file, "manual")
    [(old,)] = raw(db_file, "SELECT content FROM memos WHERE id = 7")
    with edit(db_file) as session:
        session.get(Memo, 7).content = "나" * 300
    assert old[:200].encode() not in db_file.read_bytes()   # 앱은 고친 옛 값을 지운다
    assert restore_yes(capsys, db_file, backup)[0] == 0
    assert memo_texts(db_file).count("나" * 300) == 1 and old[:200].encode() not in db_file.read_bytes()


def test_alert_acknowledgements_after_the_backup_are_kept(made, capsys):
    """백업 뒤에 누른 '확인하기'(누가, 언제)는 복구해도 그대로 — 다시 누르면 첫 확인 시각이 복구 뒤로 바뀐다.
    옮겨 주는 것이라 미리 보기 뒤에 눌러도 확인 글자는 그대로다(서버를 켠 채 미리 보기 → 상담사가 확인 → 서버를 끄고 --yes)"""
    db_file, backup, _ = made
    code_text = confirmed(capsys, db_file, backup)
    with edit(db_file) as session:
        alert = session.get(RiskAlert, 1)
        alert.acknowledged_by, alert.acknowledged_at = 1, datetime(2026, 10, 30, 10, 15)
    code, out = run(capsys, backup, "--yes", code_text, db_file=db_file)
    assert code == 0 and "백업 뒤에 누른 알림 확인 1건은 그대로" in out
    assert raw(db_file, "SELECT acknowledged_by, acknowledged_at FROM risk_alerts WHERE id = 1") == [(1, "2026-10-30 10:15:00.000000")]


def test_new_runs_after_restore_do_not_reuse_lost_numbers(made, capsys):
    """복구로 사라진 검사 번호를 새 검사가 다시 받지 않는다(결정 14 — 열람 기록, 검사 모드 탭이 번호로 가리킨다)"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        for hour in (10, 11):
            session.add(AssessmentRun(student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, hour)))
    [(lost,)] = raw(db_file, "SELECT max(id) FROM assessment_runs")
    assert restore_yes(capsys, db_file, backup)[0] == 0
    with edit(db_file) as session:
        run_after = AssessmentRun(student_id=1, assessment_id="phq_a", mode="paper", started_at=datetime(2026, 10, 30, 12))
        session.add(run_after)
        session.flush()
        assert run_after.id > lost


def test_memos_tell_each_counselor_what_went_back(made, monkeypatch, capsys):
    """복구하면 학생마다 '되돌아간 기록'이 그 학생을 맡은 상담사의 홈 메모로(암호문) — 담당 없는 학생은 모든 상담사에게, 새로 등록만은 한 줄로(3명까지는 이름).
    홈 메모 맨 위(안 한 메모보다 앞, 먼저 볼 학생부터). 다른 상담사의 메모에 남의 학생은 없다. 바뀐 것이 없으면 메모도 없다"""
    db_file, _backup, _ = made
    with edit(db_file) as session:
        session.add(Student(id=3, name="한이든", school_year=2026, grade=1, class_no=1, number=1, counselor_id=1, created_at=T0))
    backup = backups.run(db_file, "manual")
    with edit(db_file) as session:
        session.get(Student, 3).name = "한이든나"   # 먼저 볼 것이 아닌 고침 — 자리가 앞서도 메모는 먼저 볼 학생 뒤에
        session.add(RiskAlert(student_id=1, item_no=9, source="assessment_item", detail="위기", created_at=datetime(2026, 10, 30, 10, 12)))
        session.add(RiskAlert(student_id=2, item_no=9, source="assessment_item", detail="담당 없음", created_at=datetime(2026, 10, 30, 10, 20)))
        for number in (1, 2):
            session.add(Student(name=f"새학생{number}", school_year=2026, grade=1, class_no=9, number=number, counselor_id=1, created_at=datetime(2026, 10, 30, 9)))
        session.add_all([Memo(counselor_id=1, content=f"할 일 {number}", created_at=datetime(2026, 10, 2 + number, 9)) for number in range(5)])   # 안 한 메모가 여섯
    memos_before = [memo_id for (memo_id,) in raw(db_file, "SELECT id FROM memos")]
    code, out = restore_yes(capsys, db_file, backup)
    assert code == 0 and "7 상담사 홈 메모(안 한 메모 맨 위): 담당상담사 4줄, 다른상담사 1줄" in out
    assert "상담사는 홈 메모 맨 위의 '복구(" in out

    def memos(counselor: int) -> list[str]:
        return [TYPES["memos.content"].process_result_value(value, None) for memo_id, value in
                raw(db_file, "SELECT id, content FROM memos WHERE counselor_id = ?", counselor) if memo_id not in memos_before]

    mine, yours = memos(1), memos(2)
    assert any("2-1-07 강하루: 위기 응답 알림 1(10-30 10:12)" in memo and memo.endswith("다시 맞춘 뒤 체크하세요.") for memo in mine)
    assert any("3-2-12 서도담" in memo for memo in mine) and any("3-2-12 서도담" in memo for memo in yours)   # 담당 없음 → 모두에게
    assert any("백업 뒤에 등록한 학생 2명(1-9-01 새학생1, 1-9-02 새학생2)이 명단에서 빠졌습니다. 필요한 학생이면 다시 등록하세요" in memo for memo in mine)
    assert not any("강하루" in memo for memo in yours) and not any("명단을 다시 올린 뒤" in memo for memo in mine + yours)
    with served(db_file, monkeypatch) as client:   # 홈 화면이 받는 차례 그대로 — 복구 메모가 안 한 메모 맨 앞, 먼저 볼 학생부터
        home = client.get("/api/dashboard", headers={"Authorization": f"Bearer {create_access_token(1)}"}).json()
    first = [memo["content"] for memo in home["memos"][:4]]
    assert "2-1-07 강하루" in first[0] and "3-2-12 서도담" in first[1] and "1-1-01 한이든나" in first[2] and "새학생1" in first[3], first
    count = len(raw(db_file, "SELECT id FROM memos"))
    assert restore_yes(capsys, db_file, backup)[0] == 0   # 같은 백업으로 한 번 더: 앞선 복구의 메모는 남고(백업 뒤의 메모), 학생 기록은 바뀐 것이 없어 새 메모도 없다
    assert len(raw(db_file, "SELECT id FROM memos")) == count


def test_weekly_check_still_finds_a_failed_file_after_restore():
    """옮겨 붙인 풀어 보기 실패 줄('복구 전 기록: 자동, <파일>, 실패: …')에서도 그 파일 이름을 읽는다 — 복구 뒤에도 상한 파일을 다시 본다"""
    name = "이음노트-백업-school-20261029-090000.inbak"
    for detail in (f"자동, {name}, 실패: 손상", f"복구 전 기록: 자동, {name}, 실패: 손상", f"복구 전 기록(계정 a@b.kr): 자동, {name}, 실패: 손상",
                   f"자동 · {name} · 실패: 손상", f"복구 전 기록(계정 a@b.kr) · 자동 · {name} · 실패: 손상"):   # 뒤의 둘은 F18-e 전에 적힌 줄(가운뎃점) — 그대로 읽힌다
        assert backups._failed_name((datetime(2026, 10, 30), detail)) == name, detail


def test_monthly_report_shows_restores_and_carried_rows(made, capsys):
    """월간 점검: restore_db, restore_check(미리 보기 — 모든 학생의 이름, 위험 표시가 찍힘)는 '눈여겨볼 것', 옮겨 붙인 줄 수,
    백업 뒤 만든 계정의 줄은 '(복구 전 계정)'(그 계정이 누른 '지금 백업'도), 처음부터 계정이 없던 로그인 실패는 '(없는 계정)'"""
    db_file, backup, _ = made
    at = now_kst() - timedelta(hours=9)   # DB 시계는 UTC
    with edit(db_file) as session:
        newcomer = Counselor(email="new@school.kr", name="새상담사", password_hash="x", created_at=at)
        session.add(newcomer)
        session.flush()
        session.add_all([AuditLog(counselor_id=newcomer.id, action="login", target_type="counselor", target_id=newcomer.id, created_at=at),
                         AuditLog(action="login_failed", target_type="counselor", detail="nobody@school.kr", created_at=at),
                         AuditLog(counselor_id=newcomer.id, action="backup", target_type="db", detail="수동, 그 계정", created_at=at)])
    assert restore_yes(capsys, db_file, backup)[0] == 0
    engine = make_engine(f"sqlite:///{db_file}")
    with Session(engine) as session:
        text = audit_report.report(session, f"{now_kst():%Y-%m}")
    engine.dispose()
    assert "DB 복구" in text and "복구 미리 보기" in text and "복구로 옮겨 붙인 줄 5건, 덧붙임이" in text
    assert "(복구 전 계정): 로그인 1" in text and "(복구 전 계정): backup 1" in text
    assert "로그인 실패" in text and "(없는 계정)" in text


def test_output_is_cp949_safe_in_a_redirected_window(made):
    """윈도 창에서 결과를 파일로 돌려도(cp949) 멈추지 않는다 — 학생 이름의 cp949 밖 글자만 '?'"""
    db_file, backup, _ = made
    with edit(db_file) as session:
        session.add(Student(name="Zoë Nguyễn", school_year=2026, grade=1, class_no=1, number=1, counselor_id=1, created_at=datetime(2026, 10, 30, 9)))
        session.add(AuditLog(action="login_failed", target_type="counselor", detail="zoë@school.kr", created_at=now_kst() - timedelta(hours=9)))   # 월간 점검에 찍힌다
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}", "BACKUP_DIR": "", "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp949"}
    for args in ([], [str(backup)]):
        done = subprocess.run([sys.executable, "-m", "app.restore", *args], cwd=BACKEND, env=env, capture_output=True)
        out = done.stdout.decode("cp949")
        assert done.returncode == 0 and b"Error" not in done.stderr, done.stderr[-1000:]
    report = subprocess.run([sys.executable, "-m", "app.audit_report", f"{now_kst():%Y-%m}"], cwd=BACKEND, env=env, capture_output=True)
    assert report.returncode == 0 and report.stdout.decode("cp949").startswith("접속기록 점검 "), report.stderr[-1000:]   # 월간 점검도
    assert "1-1-01 Zo? Nguy?n: 새로 등록" in out and "?" not in out.replace("Zo? Nguy?n", "")
