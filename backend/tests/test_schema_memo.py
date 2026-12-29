"""DB 설계 메모(backend/db-schema.sql)가 모델보다 뒤처지지 않게 본다 (F25-r).

메모는 사람이 읽는 글이라 손으로 고친다. 그래서 표나 칸을 더하고 메모를 잊는 일이 있었다(표 넷과 칸 다섯이 빠져 있었고, 접속기록의 행위 이름 목록은 23가지에서 멈춰 있었다).
보는 것: 표와 칸의 이름, 칸이 필수인지, 가리키는 표, 접속기록(audit_logs.action)에 적는 행위 이름의 목록.
보지 않는 것: 타입, 기본값, 설명 글. 메모는 SQLite의 꼴로 적고 설명은 사람이 맞춘다.
"""
import ast
import re
from pathlib import Path

from app import models  # noqa: F401  표를 Base.metadata에 올린다
from app.database import Base

ROOT = Path(__file__).resolve().parents[2]
MEMO = (ROOT / "backend" / "db-schema.sql").read_text(encoding="utf-8")
APP = ROOT / "backend" / "app"
RAW_SQL = {"restore_db": APP / "core" / "restores.py"}   # 복구 도구가 SQL 문장으로 직접 적는 행위 이름(모델을 거치지 않는다)


def memo_tables(memo: str) -> dict[str, dict[str, dict]]:
    """메모의 CREATE TABLE 묶음에서 표마다 칸을 읽는다: 필수인지(NOT NULL, PRIMARY KEY)와 가리키는 표(REFERENCES)."""
    found = {}
    for block in re.finditer(r"^CREATE TABLE (\w+) \((.*?)^\);", memo, re.S | re.M):
        columns = {}
        for line in block.group(2).split("\n"):
            word = re.match(r"\s+([a-z_][a-z0-9_]*)\s+([A-Z].*)", line)
            if word is None:
                continue   # 주석만 있는 줄, UNIQUE (...), PRIMARY KEY (...)
            rule = word.group(2).split("--")[0]
            target = re.search(r"REFERENCES (\w+)\((\w+)\)", rule)
            columns[word.group(1)] = {"required": "NOT NULL" in rule or "PRIMARY KEY" in rule, "fk": f"{target.group(1)}.{target.group(2)}" if target else None}
        found[block.group(1)] = columns
    return found


def memo_actions(memo: str) -> set[str]:
    """메모의 action 목록에 적힌 행위 이름. '-- action ('으로 시작하는 줄의 다음 줄부터 '덧붙임' 줄 전까지가 목록이다."""
    lines = memo.split("\n")
    start = next(index for index, line in enumerate(lines) if line.startswith("-- action ("))
    names: set[str] = set()
    for line in lines[start + 1:]:
        if "덧붙임" in line:
            break
        names |= set(re.findall(r"[a-z]+(?:_[a-z]+)*", line))
    return names


def options(node: ast.AST) -> set[str] | None:
    """식이 될 수 있는 글자들: 글자 상수, 둘 중 하나(a if 조건 else b), 이어 붙이기(a + b). 그 밖의 식은 알 수 없다(None)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        first, second = options(node.body), options(node.orelse)
        return None if first is None or second is None else first | second
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = options(node.left), options(node.right)
        return None if left is None or right is None else {a + b for a in left for b in right}
    return None


def code_actions() -> set[str]:
    """서버 코드가 접속기록에 적는 행위 이름을 모두 모은다.

    세 곳에서 모은다. AuditLog(action=...)에 넣는 글. action이라는 변수에 넣는 글(그 변수가 뒤에 AuditLog로 간다).
    접속기록을 적는 도우미 함수(action 인자를 받아 AuditLog나 audit_logs에 적는 함수)를 부를 때 그 자리에 넘기는 글.
    """
    trees = {path: ast.parse(path.read_text(encoding="utf-8")) for path in sorted(APP.rglob("*.py"))}
    helpers: dict[str, int] = {}   # 도우미 함수의 이름과 action 인자의 자리
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                names = [arg.arg for arg in node.args.args]
                body = ast.dump(node)
                if "action" in names and ("AuditLog" in body or "audit_logs" in body):
                    helpers[node.name] = names.index("action")
    found: set[str] = set()
    unknown: list[str] = []
    for path, tree in trees.items():
        for node in ast.walk(tree):
            strict: list[ast.AST] = []   # 반드시 읽을 수 있어야 하는 식
            loose: list[ast.AST] = []    # 읽을 수 있으면 세는 식
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
                if name == "AuditLog" or name in helpers:
                    strict += [key.value for key in node.keywords if key.arg == "action"]
                if name in helpers and len(node.args) > helpers[name]:
                    strict.append(node.args[helpers[name]])
            elif isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "action" for target in node.targets):
                loose.append(node.value)
            for value in strict + loose:
                if isinstance(value, ast.Name) and value.id == "action":
                    continue   # 인자나 변수로 받은 글: 그 글을 넣는 자리에서 센다
                got = options(value)
                if got is not None:
                    found |= got
                elif value in strict:
                    unknown.append(f"{path.relative_to(APP).as_posix()}:{value.lineno}")
    assert unknown == [], "행위 이름을 읽지 못한 곳이 있다. 이 파일의 options가 그 식을 읽게 넓힌다"
    for name, path in RAW_SQL.items():
        assert f"'{name}'" in path.read_text(encoding="utf-8"), f"{path.name}이 {name}을 더는 적지 않는다"
        found.add(name)
    return found


def test_memo_has_every_table_and_column_of_the_models():
    memo = memo_tables(MEMO)
    real = Base.metadata.tables
    assert sorted(memo) == sorted(real), "메모의 표와 모델의 표가 다르다"
    for name, table in real.items():
        assert sorted(memo[name]) == sorted(column.name for column in table.columns), f"{name}: 메모의 칸과 모델의 칸이 다르다"
        for column in table.columns:
            noted = memo[name][column.name]
            assert noted["required"] == (not column.nullable), f"{name}.{column.name}: 필수인지가 다르다"
            targets = sorted(key.target_fullname for key in column.foreign_keys)
            assert noted["fk"] == (targets[0] if targets else None), f"{name}.{column.name}: 가리키는 표가 다르다"


def test_memo_lists_every_audit_action_the_code_writes():
    code, memo = code_actions(), memo_actions(MEMO)
    assert sorted(code - memo) == [], "메모의 action 목록에 없는 행위 이름이 있다"
    assert sorted(memo - code) == [], "코드가 더는 적지 않는 행위 이름이 메모에 남아 있다"
    counted = re.search(r"코드가 적는 (\d+)가지 전부", MEMO)
    assert counted is not None and int(counted.group(1)) == len(code), "메모에 적은 수가 실제 수와 다르다"


def test_memo_readers_notice_a_missing_column_and_a_missing_action():
    """읽는 함수가 실제로 빠진 것을 알아보는지: 메모에서 칸 한 줄과 행위 이름 하나를 지워 본다."""
    without_column = MEMO.replace("    pin_hash      TEXT,", "    -- pin_hash      TEXT,", 1)
    assert without_column != MEMO and "pin_hash" not in memo_tables(without_column)["counselors"] and "pin_hash" in memo_tables(MEMO)["counselors"]
    without_action = MEMO.replace("mark_ledger, edit_form, print_seal", "mark_ledger, edit_form", 1)
    assert without_action != MEMO and "print_seal" not in memo_actions(without_action) and "print_seal" in memo_actions(MEMO)
