r"""암호 칸 점검 (F5-1b) — 서버 시작 검사(app/main.py)와 진단 명령이 같이 쓴다. 값과 키는 어디에도 찍지 않는다.

진단(서버를 켠 채로 돌려도 된다 — 읽기만):  backend 폴더에서  .\.venv\Scripts\python.exe -m app.check_encryption
  칸마다 비어 있음 · 풀림 · 안 풀림 · 암호화 안 됨의 수와 문제 줄의 번호(20개까지)를 보여 준다. 문제가 없으면 0으로 끝난다.
"""
from pathlib import Path
import os
import sys

from sqlalchemy import inspect, text

from . import models  # noqa: F401 — 표 모델을 Base.metadata에 올린다
from .core.config import APP_ENV
from .core.crypto import PREFIX, DecryptError, is_token
from .core.encrypted_types import EncryptedType, EncryptedValue
from .database import Base, engine

ENCRYPTION_STEP = "e1f2a3b4c5d6"     # 칸 암호화 이행
BEFORE_ENCRYPTION = "d0e1f2a3b4c5"   # 그 바로 앞 — 이행 단계가 정확히 ENCRYPTION_STEP일 때만 여기로 내렸다가 다시 올려 섞인 평문을 암호화한다
# 칸 암호화 앞의 이행 단계들 — 지난 이력이라 바뀌지 않는다(시험이 alembic 이행 목록과 맞춰 본다). 이 단계의 DB에 평문이 있으면 '이행 전'
BEFORE_ENCRYPTION_STEPS = frozenset({
    "ed72e8b04103", "2215e0d666a3", "475030bcf3c0", "80721e58a67a", "ac57a131c4bd", "c1f3a2d4e5b6", "d4e5f6a7b8c9",
    "e5f6a7b8c9d0", "f6a7b8c9d0e1", "a7b8c9d0e1f2", "b8c9d0e1f2a3", "c9d0e1f2a3b4", "d0e1f2a3b4c5",
})
SHOWN = 20


def encrypted_columns() -> list[tuple[str, str, EncryptedType]]:
    """모델의 암호 칸 전부 — (표, 칸, 칸 타입). 표 순서 · 칸 순서대로"""
    return [(table.name, column.name, column.type) for table in Base.metadata.sorted_tables
            for column in table.columns if isinstance(column.type, EncryptedType)]


def command(args: str) -> str:
    """이 환경에서 그대로 칠 명령 하나 — 명령만 돌려준다(붙여 넣으면 그대로 돌게, 뒤에 아무것도 붙이지 않는다).
    개발 PC(윈도)는 backend 폴더에서, 시연 서버는 서비스 계정으로(deploy/README.md 5절과 같은 꼴)"""
    if APP_ENV == "demo":
        return f"cd /opt/ieumnote/backend && runuser -u ieumnote -- env HOME=/var/lib/ieumnote .venv/bin/python -m {args}"
    return rf".\.venv\Scripts\python.exe -m {args}"


def steps(*commands: str) -> str:
    """할 일 명령을 한 줄에 하나씩 — 오류 문장 안의 줄바꿈은 터미널에 그대로 줄로 찍힌다"""
    where = "서버에서" if APP_ENV == "demo" else "backend 폴더에서"
    return f"{where}:" + "".join(f"\n    {command(args)}" for args in commands)


def startup_check(connection) -> None:
    """서버가 켜질 때 한 번 — 이 DB가 칸 암호화 이행을 마쳤는지, DATA_KEY가 이 DB의 키인지. 아니면 RuntimeError(문장대로 하면 고쳐진다).
    칸마다 '암호화 안 된 줄 수'를 세고(글자 비교라 빠르다) 암호문 하나를 풀어 본다. 줄마다 다 풀지는 않는다 — 그건 진단 명령(scan).
    문장마다 대상 DB 경로를 싣는다 — 다른 창에 남은 DATABASE_URL로 엉뚱한 DB를 보고 있을 때 알아보게."""
    tables = set(inspect(connection).get_table_names())
    columns_of = {table: {column["name"] for column in inspect(connection).get_columns(table)} for table in tables}
    version = _version(connection, tables)
    where = f"대상 DB: {_db_path(connection)}"
    plain, sealed, sampled, broken = [], 0, [], []
    for table, column, column_type in encrypted_columns():
        if table not in tables:
            continue   # 새 DB(표를 만들기 전) — 이행 · seed가 만든다
        if column not in columns_of[table]:
            continue   # 아직 없는 칸(그 칸을 더한 이행 전) — 아래 이행 단계 검사가 알린다
        width = len(PREFIX)
        rows_plain = connection.execute(text(f"SELECT COUNT(*) FROM {table} WHERE {column} IS NOT NULL AND substr({column}, 1, {width}) <> :p"),
                                        {"p": PREFIX}).scalar()
        token = connection.execute(text(f"SELECT {column} FROM {table} WHERE substr({column}, 1, {width}) = :p LIMIT 1"), {"p": PREFIX}).scalar()
        if rows_plain:
            plain.append(f"{table}.{column} {rows_plain}줄")
        if token is None:
            continue
        sealed += 1
        sampled.append(f"{table}.{column}")
        try:
            column_type.process_result_value(token, None)
        except DecryptError:
            broken.append(f"{table}.{column}")
    if plain and (version in BEFORE_ENCRYPTION_STEPS or (version is None and not sealed)):
        raise RuntimeError(f"이 DB는 학생 기록 칸 암호화 이행 전입니다(암호화되지 않은 값: {_join(plain)}). {where}\n"
                           f"서버를 끈 채 이행을 먼저 돌리세요. {steps('alembic upgrade head')}{_restart_hint()}")
    if sampled and len(broken) == len(sampled):
        raise RuntimeError(f"DATA_KEY가 이 DB의 키가 아닙니다(암호 칸 {len(sampled)}개 모두 풀리지 않음). {where}\n"
                           f".env의 DATA_KEY가 이 DB를 암호화할 때의 값인지 확인하세요.{_restart_hint()}{_reset_hint()}")
    if plain and (version == ENCRYPTION_STEP or version is None):
        raise RuntimeError(f"칸 암호화 이행은 끝났는데 암호화되지 않은 값이 있습니다({_join(plain)}). {where}\n"
                           "서버를 끈 채 내렸다가 다시 올려 모두 암호화하세요 — 내리기는 평문을 그대로 두고, 올리기가 모두 암호화합니다. "
                           f"{steps('alembic downgrade ' + BEFORE_ENCRYPTION, 'alembic upgrade head')}{_restart_hint()}")
    if plain:   # 칸 암호화 뒤의 이행 단계 — 내렸다 올리면 그 뒤 이행의 기록까지 되돌린다
        raise RuntimeError(f"암호화되지 않은 값이 있습니다({_join(plain)}). {where}\n"
                           f"지금 이행 단계({version})에서는 내렸다가 올리는 방법을 쓰지 않습니다 — 뒤 이행의 기록까지 되돌립니다. "
                           f"서버를 끈 채 진단 결과를 그대로 알려 주세요. {steps('app.check_encryption')}")
    if broken:
        raise RuntimeError(f"DATA_KEY는 맞지만 일부 칸의 값을 풀 수 없습니다({_join(broken)}) — DB가 손상됐거나 다른 키로 쓴 값이 섞였습니다. {where}\n"
                           f"DB를 지우지 말고 진단 결과를 알려 주세요. {steps('app.check_encryption')}\n"
                           "칸을 더한 이행(f2a3b4c5d6e7 — session_notes.neis_type)을 다른 키로 돌린 것이면: 서버를 끈 채 맞는 키로 "
                           f"{steps('alembic downgrade e1f2a3b4c5d6', 'alembic upgrade head')}")
    head, known = migration_head()   # 이행을 빼먹고 새 코드로 켜면(없는 칸을 읽다 멈춤) 문장으로 알린다 (F9-a)
    if version is not None and head is not None and version != head:
        if version in known:
            raise RuntimeError(f"이 DB의 이행 단계({version})가 지금 코드({head})보다 낮습니다. {where}\n"
                               f"서버를 끈 채 이행을 먼저 돌리세요. {steps('alembic upgrade head')}{_restart_hint()}")
        raise RuntimeError(f"지금 코드가 모르는 이행 단계({version})의 DB입니다(더 새 코드가 만든 DB). {where}\n"
                           "코드를 그 판 이상으로 받은 뒤 다시 켜세요.")


def migration_head() -> tuple[str | None, set[str]]:
    """코드의 이행 목록 — (head, 아는 단계 전부). 이행 파일을 읽지 못하면 (None, 빈 집합) — 그때는 단계를 견주지 않는다"""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        script = ScriptDirectory.from_config(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")))
        heads = script.get_heads()
        return (heads[0] if len(heads) == 1 else None), {revision.revision for revision in script.walk_revisions()}
    except Exception:   # 이행 폴더가 없는 설치본 등 — 시작을 막지 않는다
        return None, set()


def scan(connection) -> list[dict]:
    """진단: 칸마다 모든 줄을 풀어 본다 — 비어 있음 · 풀림 · 안 풀림 · 암호화 안 됨의 수와 문제 줄 번호."""
    tables = set(inspect(connection).get_table_names())
    report = []
    for table, column, column_type in encrypted_columns():
        if table not in tables:
            continue
        if column not in {found["name"] for found in inspect(connection).get_columns(table)}:
            continue   # 아직 없는 칸(그 칸을 더한 이행 전)
        counts = {"null": 0, "ok": 0, "unreadable": 0, "plain": 0}
        bad_ids = []
        for row_id, value in connection.execute(text(f"SELECT id, {column} FROM {table} ORDER BY id")):
            if value is None:
                counts["null"] += 1   # 값 칸(EncryptedValue)은 비어 있음도 암호문이라 0이어야 한다 — 원문 SQL로 넣은 줄
                if isinstance(column_type, EncryptedValue):
                    bad_ids.append(row_id)
                continue
            if not is_token(value):
                counts["plain"] += 1
                bad_ids.append(row_id)
                continue
            try:
                column_type.process_result_value(value, None)
                counts["ok"] += 1
            except DecryptError:
                counts["unreadable"] += 1
                bad_ids.append(row_id)
        report.append({"column": f"{table}.{column}", "value_column": isinstance(column_type, EncryptedValue), **counts, "bad_ids": bad_ids})
    return report


def _version(connection, tables: set[str]) -> str | None:
    """이행 단계(alembic_version) — 표가 없으면(시험 DB · 이행을 거치지 않은 DB) None"""
    if "alembic_version" not in tables:
        return None
    return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _db_path(connection) -> str:
    return os.path.abspath(connection.engine.url.database or "")


def _join(names: list[str]) -> str:
    return ", ".join(names[:5]) + (f" 외 {len(names) - 5}개" if len(names) > 5 else "")


def _restart_hint() -> str:
    """개발 PC의 --reload 서버는 .py 파일만 지켜본다 — DB · .env를 고친 뒤 저절로 다시 뜨지 않는다(시연 서버는 systemd가 3초마다 다시 켠다)"""
    return "\n고친 뒤에는 서버 창에서 Ctrl+C로 끄고 다시 켜세요(--reload는 .env · DB가 바뀐 것을 모릅니다)." if APP_ENV == "dev" else ""


def _reset_hint() -> str:
    """키를 잃었을 때 — 가상 데이터만 있는 개발 · 시연 DB는 새로 만든다. 설치형(prod)엔 쓰지 않는다(실데이터는 복구 코드, F14)"""
    if APP_ENV == "dev":
        return f"\n키를 되찾을 수 없으면, 개발 DB는 가상 데이터라 새로 만들 수 있습니다(기록이 모두 지워집니다). {steps('app.seed')}"
    if APP_ENV == "demo":
        return "\n키를 되찾을 수 없으면 deploy/README.md 5절 '키를 잃었을 때'대로 새로 만듭니다."
    return ""


def main() -> int:
    with engine.connect() as connection:
        version = _version(connection, set(inspect(connection).get_table_names()))
        report = scan(connection)
    # 출력 줄엔 긴 줄표를 쓰지 않는다 — 결과를 파일로 돌리면(> 결과.txt) 윈도 기본 인코딩(cp949)에 없는 글자라 print가 멈춘다
    print(f"칸 암호화 점검 · 대상 DB: {os.path.abspath(engine.url.database or '')} · 이행 단계: {version or '없음'} (값과 키는 찍지 않습니다)")
    print(f"{'표.칸':<32}{'비어 있음':>8}{'풀림':>8}{'안 풀림':>8}{'암호화 안 됨':>12}")
    problems = []
    for row in report:
        print(f"{row['column']:<32}{row['null']:>8}{row['ok']:>8}{row['unreadable']:>8}{row['plain']:>12}")
        if row["bad_ids"]:
            ids = ", ".join(str(row_id) for row_id in row["bad_ids"][:SHOWN])
            more = f" 외 {len(row['bad_ids']) - SHOWN}줄" if len(row["bad_ids"]) > SHOWN else ""
            problems.append(f"  {row['column']}: 문제 줄 id {ids}{more}")
    if not problems:
        if sum(row["ok"] + row["unreadable"] + row["plain"] for row in report) == 0:
            print("검사할 암호문이 없습니다(학생 기록이 없는 DB) — 키가 맞는지는 알 수 없습니다.")   # 실행기의 '학교 가져오기'(F14-c)가 2를 '검증 못 함'으로 읽는다
            return 2
        print("이상 없음: 모든 값이 이 키로 풀립니다.")
        return 0
    print("문제가 있는 줄(값 칸의 '비어 있음'도 문제: 앱은 None도 암호문으로 쓴다):")
    print("\n".join(problems))
    unreadable = any(row["unreadable"] for row in report)
    if not unreadable and version in BEFORE_ENCRYPTION_STEPS:
        print(f"칸 암호화 이행 전의 DB입니다. 서버를 끈 채 이행을 돌리세요. {steps('alembic upgrade head')}")
    elif not unreadable and version == ENCRYPTION_STEP:
        print(f"서버를 끈 채 내렸다가 다시 올리면 모두 암호화됩니다. {steps('alembic downgrade ' + BEFORE_ENCRYPTION, 'alembic upgrade head')}")
    else:
        print("DB를 지우지 말고 이 결과를 그대로 알려 주세요.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
