"""화면의 낱말 규칙 (F25-t, 결정 160): 기록과 파일에 하는 일은 화면 어디서나 한 낱말로 적는다.
삭제(지우다), 변경(바꾸다), 수정(고치다), 업로드(올리다), 다운로드(받다, 내려받다), 복원(되살리다. 확인 창의 '되돌릴까요'도).
목록이나 상태를 서버에서 읽어 오는 일은 '불러오다'로 적는다('목록을 받지 못했습니다'가 아니라 '불러오지 못했습니다').
피드백 2026-12-04의 11번("문구 규칙 통일")과 요구 사항 2026-11-26("화면의 버튼과 상태 글은 입말 대신 업무용 말로")에 따른다.
보는 곳: 화면 코드(frontend/src의 .ts와 .tsx, 주석 제외)의 글 전부. 서버(backend/app의 routers와 services)에서는 진행 글('중…'이 든 문자열)과
모델 다운로드의 상태 글, 실적 집계 파일의 칸 이름만. 없앤 칸 이름 둘('나이스에 올린 줄', '채울 줄')은 서버의 어느 문자열에도 쓰지 않는다.
보지 않는 곳: 서버가 보내는 거절 문장과 안내 문장(이번 단위에서 바꾸지 않았다), 터미널 도구의 글.
뜻이 다른 줄(학생이 그림을 지운 곳 같은 것)은 KEEP에 까닭과 함께 적는다."""
import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments

ROOT = Path(__file__).resolve().parents[2]
# 화면에서 쓰지 않는 말. '받다'는 다른 뜻(허락을 받은, 알림을 받지 못하고, 코드를 받아)으로도 쓰여서 꼴을 좁혀 적는다:
# 받는 것이 모델, 파일, 목록, 상태, 양식일 때(같은 문장 안에서 그 말 뒤 스물네 글자 안의 '받')와 '하나를 받으세요'. 그때는 다운로드나 불러오기로 적는다
OLD_WORDS = re.compile(
    r"지[우웠울워운웁움]|바[꾸꿨꿀꿔꾼꿉꿈]|고[치쳤칠쳐친칩침]|올[리렸린려릴립]|내려받|받기|받는 중|받은 모델"
    r"|(?:모델|파일|목록|상태|양식)[은는이가을를]?[^.]{0,24}받|하나를 받|되살|되돌릴까요|채울 줄"
)
# 서버의 상태 글과 칸 이름에서 쓰지 않는 말(진행 글은 OLD_WORDS로 본다)
SERVER_OLD = re.compile(r"모델을 받는|모델을 받았|모델을 올리는|나이스에 올린 줄|채울 줄")

# 옛말처럼 보이지만 버튼의 일이 아닌 글: (파일, 그 줄에 든 글, 까닭). 줄에서 이 글을 뺀 나머지만 본다
KEEP = [
    ("frontend/src/drawing.ts", "지우개", "그림검사의 준비물"),
    ("frontend/src/drawing.ts", "종이를 바꿔 가며", "학생이 종이를 바꾸는 일"),
    ("frontend/src/components/DrawingRecordForm.tsx", "지운 곳", "학생이 그림에서 지운 곳(관찰 칸의 예시)"),
]


def screen_offenders(text: str, keep: list[str]) -> list[tuple[int, str]]:
    """화면 코드 한 파일에서 옛말이 든 줄 (줄 번호, 줄 글). keep의 글은 줄에서 빼고 본다"""
    found = []
    for no, line in enumerate(ts_lines_without_comments(text), 1):
        rest = line
        for phrase in keep:
            rest = rest.replace(phrase, "")
        if OLD_WORDS.search(rest):
            found.append((no, line.strip()))
    return found


def server_offenders(source: str) -> list[int]:
    """서버 코드 한 파일에서 옛말이 든 진행 글, 상태 글, 칸 이름의 줄 번호. 독스트링은 보지 않는다"""
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    return sorted({node.lineno for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
                   and (("중…" in node.value and OLD_WORDS.search(node.value)) or SERVER_OLD.search(node.value))})


def test_screen_text_uses_one_word_per_action():
    found = []
    for path in sorted((ROOT / "frontend" / "src").rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        rel = path.relative_to(ROOT).as_posix()
        for no, line in screen_offenders(path.read_text(encoding="utf-8"), [phrase for name, phrase, _why in KEEP if name == rel]):
            found.append(f"{rel}:{no}: {line[:120]}")
    for folder in ("routers", "services"):
        for path in sorted((ROOT / "backend" / "app" / folder).rglob("*.py")):
            for no in server_offenders(path.read_text(encoding="utf-8")):
                found.append(f"{path.relative_to(ROOT).as_posix()}:{no}: 진행 글, 상태 글, 칸 이름")
    assert not found, "화면의 글은 삭제, 변경, 수정, 업로드, 다운로드, 복원으로 적는다(뜻이 다른 줄은 KEEP에):\n" + "\n".join(found)


def test_every_kept_phrase_is_still_there():
    """KEEP의 줄이 사라졌으면 표에서도 뺀다(쓰이지 않는 예외가 남지 않게)"""
    gone = [f"{name}: {phrase}" for name, phrase, _why in KEEP if phrase not in (ROOT / name).read_text(encoding="utf-8")]
    assert not gone, "KEEP에 적힌 글이 그 파일에 없다:\n" + "\n".join(gone)


def test_the_checker_catches_old_words_but_not_comments_or_kept_phrases():
    """검사기가 실제로 잡는지: 버튼, 진행 글, 확인 창, 안내 문장의 옛말은 잡고, 주석과 바른 낱말과 KEEP의 글은 지나친다."""
    sample = "\n".join([
        '<button type="button" onClick={() => remove(row)}>축어록 지우기</button>',      # 1 버튼
        '<button type="submit">{busy ? "올리는 중…" : "업로드"}</button>',                 # 2 진행 글
        'if (!window.confirm("이 메모를 지울까요?")) return',                              # 3 확인 창
        '<p className="muted">시작 후에는 바꿀 수 없습니다</p>',                           # 4 안내 문장
        '<p className="muted">검토해 고친 뒤 덧붙이세요</p>',                              # 5 안내 문장
        '<button type="button">삭제</button>  // 주석의 지우기는 지나친다',                # 6 바른 낱말과 주석
        'prepare: "A4 용지, 연필, 지우개를 준비합니다."',                                  # 7 KEEP의 글
        'const text = "지우개로 지운 곳"',                                                 # 8 KEEP의 글을 빼도 옛말이 남는다
        '<label className="link-button">바꾸기<input type="file" accept="image/*" hidden /></label>',   # 9 문자열 속의 /* 는 주석이 아니다
        '<th>채울 줄</th><td>{"받은 모델이 없습니다"}</td>  {/* 주석 */}',                 # 10 칸 이름과 상태 글
        '<p>허락을 받은 척도입니다. 새 코드를 받아 주세요.</p>',                           # 11 다른 뜻의 받다는 지나친다
        '<p className="muted">모델은 {pcName}에만 받고 그 안에서만 돕니다.</p>',           # 12 받는 것이 모델
        'setError("상담구분 목록을 받지 못했습니다. 잠시 뒤 다시 눌러 주세요.")',          # 13 받는 것이 목록(불러오기)
        '<p>모델이 아직 없습니다. 축어록을 쓰려면 하나를 받으세요(인터넷 필요).</p>',      # 14 하나를 받으세요
        'if (window.confirm("기본 양식으로 되돌릴까요?")) reset()',                        # 15 복원 버튼의 확인 창
        '<p>목록은 그대로입니다. 연결이 끊겨 새 알림을 받지 못하고 있습니다.</p>',         # 16 알림을 받는 일은 지나친다(앞 문장의 '목록'은 마침표 뒤의 '받'과 묶이지 않는다)
        '<p>저장하지 않았습니다. 나가면 적은 내용이 사라집니다. 나갈까요?</p>',            # 17 바른 글
    ])
    assert [no for no, _ in screen_offenders(sample, ["지우개"])] == [1, 2, 3, 4, 5, 8, 9, 10, 12, 13, 14, 15]
    assert [no for no, _ in screen_offenders(sample, [])] == [1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 14, 15]
    server = "\n".join([
        '"""독스트링의 채울 줄은 지나친다"""',
        'A = f"{name} 모델을 받는 중… (1GB)"',            # 2 진행 글
        'B = "모델 다운로드 중…"',
        'C = "지울 수 없습니다."',                         # 거절 문장은 지나친다
        'D = f"{name} 모델을 받았습니다."',                # 5 상태 글
        'E = ["나이스에 올린 줄", 1, "채울 줄", 2]',       # 6 칸 이름
        'F = "모델을 받은 뒤 다시 눌러 주세요."',          # 안내 문장은 지나친다
    ])
    assert server_offenders(server) == [2, 5, 6]
