"""화면의 제목과 링크가 메뉴의 이름과 같은지 확인한다."""

import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend" / "src"
# 메뉴 한 줄
LEAF = re.compile(r'\{ key: "[^"]+", to: "([^"]+)", label: "([^"]+)"')
OWN_TITLE = ("/", "/schedule")
# 메뉴의 주소와 화면 파일. /exports는 아래에서 따로 확인한다
PAGES = {
    "/students": "StudentsPage.tsx",
    "/students/new": "StudentRegisterPage.tsx",
    "/assess": "AssessStartPage.tsx",
    "/assess/class": "ClassStartPage.tsx",
    "/external": "ExternalResultsPage.tsx",
    "/assessments": "AssessmentsPage.tsx",
    "/settings": "SettingsPage.tsx",
}
# 더는 쓰지 않는 화면 이름
OLD_NAMES = re.compile(
    r"""실적 내보내기|검사 시작['"’]?(?:의|으로|에서| 화면| 목록| 메뉴)|← 검사 시작|학급 실시['"’]? 화면"""
)
# 주소를 글자로 적은 링크와 그 문구
LINK = re.compile(r'<Link\b[^>]*\bto="([^"]+)"[^>]*>([^<]*)')


def code(rel: str) -> str:
    """주석을 지운 화면 코드."""
    return "\n".join(ts_lines_without_comments((SRC / rel).read_text(encoding="utf-8")))


def menu() -> list[tuple[str, str]]:
    """왼쪽 메뉴의 (주소, 이름)."""
    source = code("components/NavMenu.tsx")
    leaves = LEAF.findall(source)
    rows = len(re.findall(r'\bto: "', source))
    assert len(leaves) == rows and rows >= 10, (
        f"components/NavMenu.tsx의 메뉴 {rows}줄 가운데 {len(leaves)}줄만 읽었다(메뉴를 적는 꼴이 바뀌었으면 LEAF를 고친다): {leaves}"
    )
    return leaves


def test_page_title_is_the_menu_label():
    exports = code("pages/ExportsPage.tsx")
    wrong = []
    for to, label in menu():
        if to in OWN_TITLE:
            continue
        if to.startswith("/exports"):
            tab = to.partition("?tab=")[2] or "neis"
            if f'["{tab}", "{label}"]' not in exports:
                wrong.append(f'{label}: pages/ExportsPage.tsx의 DOCS에 ["{tab}", "{label}"]가 없음')
            continue
        page = PAGES.get(to)
        if page is None:
            wrong.append(f"{label}: 이 테스트의 PAGES에 {to}의 화면 파일을 적어 주세요")
            continue
        heads = [line.strip() for line in code(f"pages/{page}").split("\n") if "<h2" in line]
        if not any(f">{label}</h2>" in line or f'"{label}"}}</h2>' in line for line in heads):
            wrong.append(f"{label}: pages/{page}의 제목 줄에 이 이름이 없음: {heads}")
    assert not wrong, "화면 제목이 메뉴의 이름과 다름:\n" + "\n".join(wrong)


def test_browser_title_is_the_menu_label():
    titles = (SRC / "pageTitle.ts").read_text(encoding="utf-8")
    wrong = []
    for to, label in menu():
        if "?" in to:
            continue
        pattern = "/^" + to.replace("/", "\\/") + "$/"
        if f'[{pattern}, "{label}"]' not in titles:
            wrong.append(f'{label}: pageTitle.ts에 [{pattern}, "{label}"] 줄이 없음')
    assert not wrong, "브라우저 탭의 제목이 메뉴의 이름과 다름:\n" + "\n".join(wrong)


def test_links_call_the_screen_by_its_menu_label():
    labels = {to: label for to, label in menu() if to not in OWN_TITLE}
    wrong = []
    for path in sorted(SRC.rglob("*.tsx")):
        rel = path.relative_to(SRC).as_posix()
        for to, words in LINK.findall(code(rel)):
            if to in labels and labels[to] not in words:
                wrong.append(f"{rel}: {to}로 가는 링크의 글에 '{labels[to]}'가 없음: {words.strip()[:60]}")
    assert not wrong, "링크의 글이 가는 화면의 이름을 부르지 않음:\n" + "\n".join(wrong)


def test_no_screen_is_called_by_its_old_title():
    found = []
    for path in sorted([*SRC.rglob("*.ts"), *SRC.rglob("*.tsx")]):
        rel = path.relative_to(SRC).as_posix()
        for no, line in enumerate(ts_lines_without_comments(path.read_text(encoding="utf-8")), 1):
            if OLD_NAMES.search(line):
                found.append(f"{rel}:{no}: {line.strip()[:90]}")
    assert not found, "옛 화면 이름이 남아 있음:\n" + "\n".join(found)


def server_strings(path: Path) -> list[tuple[int, str]]:
    """서버 코드의 문자열. (줄 번호, 내용)"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                docstrings.add(id(first.value))
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


def test_no_server_sentence_calls_a_screen_by_its_old_title():
    app = ROOT / "backend" / "app"
    found = []
    for path in sorted([*(app / "routers").rglob("*.py"), *(app / "services").rglob("*.py"), app / "deps.py"]):
        for no, text in server_strings(path):
            if OLD_NAMES.search(text):
                found.append(f"{path.relative_to(ROOT).as_posix()}:{no}: {text.strip()[:90]}")
    assert not found, "서버 문장에 옛 화면 이름이 남아 있음:\n" + "\n".join(found)
