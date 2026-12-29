"""사용자가 읽는 글의 규칙(요구 사항 2026-11-02, 2026-11-10): 가운뎃점(·)과 줄표(—, –)를 쓰지 않는다 — 기계가 쓴 글처럼 보인다(GAD-7 검사지 · 그림검사 기록지 리뷰).
훑는 곳: 화면 글(frontend/src의 .ts/.tsx, 주석 제외), 검사 정의(data/assessments), 서버가 사람에게 보내는 문구(backend/app의 문자열 상수 — 독스트링 · 주석 제외),
윈도 설치 안내(deploy/windows의 실행기 문구 · 설치 안내 · README). 옛 기록을 읽는 정규식처럼 꼭 남겨야 하는 줄은 그 줄에 'text-ok'를 적는다.
주석과 독스트링은 개발자끼리 읽는 글이라 그대로 둔다."""
import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments   # 화면 코드의 주석 걷기 (F25-t: 문자열 속의 '/*'를 주석으로 읽던 구멍을 메웠다)

ROOT = Path(__file__).resolve().parents[2]
SYMBOLS = re.compile(r"[·—–ㆍ•]")   # · — – ㆍ •
ALLOW = "text-ok"


def python_string_lines(path: Path) -> list[tuple[int, str]]:
    """문자열 상수(독스트링 제외)가 걸친 줄 — (줄 번호, 줄 글)"""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    numbers = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings and SYMBOLS.search(node.value):
            numbers.update(range(node.lineno, node.end_lineno + 1))
    lines = source.split("\n")
    return [(no, lines[no - 1]) for no in sorted(numbers)]


def offenders() -> list[str]:
    found = []
    for path in sorted((ROOT / "frontend" / "src").rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        for no, line in enumerate(ts_lines_without_comments(path.read_text(encoding="utf-8")), 1):
            if SYMBOLS.search(line) and ALLOW not in line:
                found.append(f"{path.relative_to(ROOT)}:{no}: {line.strip()[:120]}")
    for path in sorted((ROOT / "backend" / "data" / "assessments").glob("*.json")):
        for no, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            if SYMBOLS.search(line):
                found.append(f"{path.relative_to(ROOT)}:{no}: {line.strip()[:120]}")
    for path in sorted((ROOT / "backend" / "app").rglob("*.py")) + [ROOT / "deploy" / "windows" / "ieumnote.py"]:
        for no, line in python_string_lines(path):
            if SYMBOLS.search(line) and ALLOW not in line:
                found.append(f"{path.relative_to(ROOT)}:{no}: {line.strip()[:120]}")
    install = ROOT / "deploy" / "windows" / "install.ps1"
    for no, line in enumerate(install.read_text(encoding="utf-8-sig").split("\n"), 1):
        if "Write-Host" in line and SYMBOLS.search(line):
            found.append(f"{install.relative_to(ROOT)}:{no}: {line.strip()[:120]}")
    readme = ROOT / "deploy" / "windows" / "README.md"
    for no, line in enumerate(readme.read_text(encoding="utf-8").split("\n"), 1):
        if SYMBOLS.search(line):
            found.append(f"{readme.relative_to(ROOT)}:{no}: {line.strip()[:120]}")
    return found


def test_user_facing_text_has_no_middle_dots_or_dashes():
    found = offenders()
    assert not found, "가운뎃점(·) · 줄표(— –)가 든 글 — 쉼표 · 조사 · 괄호 · 마침표로 바꾼다:\n" + "\n".join(found)


def test_the_checker_itself_catches_both_symbols(tmp_path):
    """검사기가 실제로 잡는지 — 주석의 기호는 두고, 문자열의 기호는 잡는다."""
    sample = tmp_path / "sample.py"
    sample.write_text('"""독스트링 · 둔다"""\nA = "학년 · 반"  # 주석 — 둔다\nB = "괜찮은 글"\nC = f"{A} — 줄표"\n', encoding="utf-8")
    assert [no for no, _ in python_string_lines(sample)] == [2, 4]
    assert ts_lines_without_comments('const a = "가 · 나" // 주석 · 둔다\nconst u = "https://x.kr" // 둔다') == ['const a = "가 · 나" ', 'const u = "https://x.kr" ']
    # 문자열 속의 '/*'는 주석의 시작이 아니다 (F25-t): 전에는 accept="image/*" 뒤의 코드가 다음 주석 끝까지 검사에서 빠졌다
    hole = '<input accept="image/*" />\n<b>가 · 나</b>\n{/* 주석 · 둔다 */}\n<i>다</i>'
    assert ts_lines_without_comments(hole) == ['<input accept="image/*" />', '<b>가 · 나</b>', '{}', '<i>다</i>']
