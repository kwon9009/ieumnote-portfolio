"""화면 이름 규칙 (F25-w, 결정 161): 화면 제목은 그 화면을 여는 메뉴의 이름과 같고, 다른 화면에서 그 화면으로 가는 링크도 그 이름을 부른다.
근거: 미국 보건복지부 「Research-Based Web Design & Usability Guidelines」 10:5
"Make the link text consistent with the title or headings on the destination (i.e., target) page."
메뉴를 하나씩 눌러 제목을 견주는 일은 브라우저 검사(frontend/e2e/icons.mjs)가 한다. 여기서는 화면 코드의 글만 읽어 빨리 본다. 옛 이름은 서버가 보내는 문장에서도 찾는다.
홈과 일정은 보지 않는다: 홈의 제목은 '오늘의 상담 노트'이고 일정의 제목은 보고 있는 달이다(F25-w에서 그대로 두었다).
'검사 시작'(학생과 케이스 화면, 일정 줄의 버튼)과 '학급 실시'(실시 방식의 이름)는 지금도 쓰는 말이라 막지 않는다. 막는 것은 그 말로 화면을 부르는 꼴이다."""
import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend" / "src"
# 메뉴의 한 줄: { key: "assess", to: "/assess", label: "개인 검사", ... }
LEAF = re.compile(r'\{ key: "[^"]+", to: "([^"]+)", label: "([^"]+)"')
OWN_TITLE = ("/", "/schedule")   # 제목이 메뉴의 이름이 아닌 화면(홈, 일정)
# 메뉴가 여는 주소와 그 화면의 파일(frontend/src/pages). 서류 묶음(/exports)은 아래에서 따로 본다. 메뉴에 화면을 더하면 여기에도 더한다
PAGES = {
    "/students": "StudentsPage.tsx", "/students/new": "StudentRegisterPage.tsx", "/assess": "AssessStartPage.tsx", "/assess/class": "ClassStartPage.tsx",
    "/external": "ExternalResultsPage.tsx", "/assessments": "AssessmentsPage.tsx", "/settings": "SettingsPage.tsx",
}
# 옛 제목으로 화면을 부르는 꼴: 없어진 이름 '실적 내보내기', 화면 이름으로 쓴 '검사 시작'(검사 시작의, 검사 시작으로, 검사 시작 목록, 검사 시작 메뉴)과 '학급 실시 화면'.
# 이름을 따옴표로 감싼 꼴도 본다(메뉴의 '검사 시작'에서). 버튼을 가리키는 글('검사 시작'을 누르면)과 실시 방식의 이름(학급 실시를 열 수 없습니다)은 막지 않는다.
# '← 학급 실시'는 막지 않는다: 진행 화면의 제목이 '학급 실시'라 그 화면으로 돌아가는 링크에는 맞는 글이다. 학급 검사로 가는 링크의 글은 아래의 링크 테스트가 본다
OLD_NAMES = re.compile(r"""실적 내보내기|검사 시작['"’]?(?:의|으로|에서| 화면| 목록| 메뉴)|← 검사 시작|학급 실시['"’]? 화면""")
# 글자 그대로 적은 주소로 가는 링크와 그 글: <Link to="/assess/class">학급 검사 …</Link>
LINK = re.compile(r'<Link\b[^>]*\bto="([^"]+)"[^>]*>([^<]*)')


def code(rel: str) -> str:
    """주석을 걷어 낸 화면 코드 한 파일(frontend/src 아래의 경로)"""
    return "\n".join(ts_lines_without_comments((SRC / rel).read_text(encoding="utf-8")))


def menu() -> list[tuple[str, str]]:
    """왼쪽 메뉴의 (주소, 이름)들"""
    source = code("components/NavMenu.tsx")
    leaves = LEAF.findall(source)
    rows = len(re.findall(r'\bto: "', source))   # 메뉴의 줄마다 주소가 하나 있다. 한 줄이라도 못 읽으면 그 화면은 아래 테스트들이 말없이 건너뛴다
    assert len(leaves) == rows and rows >= 10, f"components/NavMenu.tsx의 메뉴 {rows}줄 가운데 {len(leaves)}줄만 읽었다(메뉴를 적는 꼴이 바뀌었으면 LEAF를 고친다): {leaves}"
    return leaves


def test_page_title_is_the_menu_label():
    """메뉴의 이름이 그 화면의 제목 줄(h2)에 있다. 서류 묶음은 pages/ExportsPage.tsx의 표(DOCS)에 [주소의 값, 이름]으로 있다"""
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
    """브라우저 탭의 제목 표(pageTitle.ts)에도 메뉴의 이름이 그대로 있다.
    서류 묶음은 주소가 /exports 하나라 나이스 업로드만 표에 있고, 나머지는 고른 서류의 이름이다(같은 파일의 EXPORT_TITLES)"""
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
    """메뉴 화면으로 가는 링크의 글에는 그 메뉴의 이름이 들어 있다('← 개인 검사로', '학급 검사 (컴퓨터실에서 반 전체) →').
    주소에 학생이나 탭이 붙은 링크(to={`/assess?student=…`}의 '검사 시작' 버튼)는 그 화면의 한 가지 일을 바로 여는 버튼이라 보지 않는다"""
    labels = {to: label for to, label in menu() if to not in OWN_TITLE}
    wrong = []
    for path in sorted(SRC.rglob("*.tsx")):
        rel = path.relative_to(SRC).as_posix()
        for to, words in LINK.findall(code(rel)):
            if to in labels and labels[to] not in words:
                wrong.append(f"{rel}: {to}로 가는 링크의 글에 '{labels[to]}'가 없음: {words.strip()[:60]}")
    assert not wrong, "링크의 글이 가는 화면의 이름을 부르지 않음:\n" + "\n".join(wrong)


def test_no_screen_is_called_by_its_old_title():
    """옛 제목으로 화면을 부르는 글이 화면 코드에 없다"""
    found = []
    for path in sorted([*SRC.rglob("*.ts"), *SRC.rglob("*.tsx")]):
        rel = path.relative_to(SRC).as_posix()
        for no, line in enumerate(ts_lines_without_comments(path.read_text(encoding="utf-8")), 1):
            if OLD_NAMES.search(line):
                found.append(f"{rel}:{no}: {line.strip()[:90]}")
    assert not found, "옛 화면 이름이 남아 있음:\n" + "\n".join(found)


def server_strings(path: Path) -> list[tuple[int, str]]:
    """서버 코드 한 파일의 문자열(줄 번호, 글). 독스트링은 뺀다: 화면에 가지 않는 글이다"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    return [(node.lineno, node.value) for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


def test_no_server_sentence_calls_a_screen_by_its_old_title():
    """서버가 화면으로 보내는 문장(거절 문장, 안내 문장)도 옛 제목으로 화면을 부르지 않는다. 주석과 독스트링은 보지 않는다"""
    app = ROOT / "backend" / "app"
    found = []
    for path in sorted([*(app / "routers").rglob("*.py"), *(app / "services").rglob("*.py"), app / "deps.py"]):
        for no, text in server_strings(path):
            if OLD_NAMES.search(text):
                found.append(f"{path.relative_to(ROOT).as_posix()}:{no}: {text.strip()[:90]}")
    assert not found, "서버 문장에 옛 화면 이름이 남아 있음:\n" + "\n".join(found)
