"""화면과 문서의 문구에 가운뎃점과 줄표를 쓰지 않았는지 확인한다. 꼭 필요한 줄에는 text-ok를 적는다."""

import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments

ROOT = Path(__file__).resolve().parents[2]
SYMBOLS = re.compile(r"[·—–ㆍ•]")
ALLOW = "text-ok"


def python_string_lines(path: Path) -> list[tuple[int, str]]:
    """기호가 있는 문자열 상수의 줄. docstring은 뺀다."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstrings.add(id(body[0].value))
    numbers = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and SYMBOLS.search(node.value)
        ):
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
    assert not found, "가운뎃점이나 줄표가 있는 문구:\n" + "\n".join(found)


def test_the_checker_itself_catches_both_symbols(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(
        '"""독스트링 · 둔다"""\nA = "학년 · 반"  # 주석 — 둔다\nB = "괜찮은 글"\nC = f"{A} — 줄표"\n', encoding="utf-8"
    )
    assert [no for no, _ in python_string_lines(sample)] == [2, 4]
    assert ts_lines_without_comments('const a = "가 · 나" // 주석 · 둔다\nconst u = "https://x.kr" // 둔다') == [
        'const a = "가 · 나" ',
        'const u = "https://x.kr" ',
    ]
    # accept="image/*"의 '/*'는 주석이 아니다
    hole = '<input accept="image/*" />\n<b>가 · 나</b>\n{/* 주석 · 둔다 */}\n<i>다</i>'
    assert ts_lines_without_comments(hole) == ['<input accept="image/*" />', "<b>가 · 나</b>", "{}", "<i>다</i>"]
