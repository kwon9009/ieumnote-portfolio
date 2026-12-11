"""화면의 낱말 규칙 (F25-t, 결정 160): 기록과 파일에 하는 일은 화면 어디서나 한 낱말로 적는다.
삭제(지우다), 변경(바꾸다), 수정(고치다), 업로드(올리다), 다운로드(받다, 내려받다), 복원(되살리다. 확인 창의 '되돌릴까요'도).
목록이나 상태를 서버에서 읽어 오는 일은 '불러오다'로 적는다('목록을 받지 못했습니다'가 아니라 '불러오지 못했습니다').
F25-v부터: PIN을 없애는 일과 붙인 그림을 떼는 일도 '삭제'로, 백업으로 되돌린 일도 '복원'으로 적는다(옆의 버튼이나 같은 일의 다른 화면과 낱말이 어긋나던 짝).
피드백 2026-12-04의 11번("문구 규칙 통일")과 요구 사항 2026-11-26("화면의 버튼과 상태 글은 입말 대신 업무용 말로")에 따른다.
보는 곳: 화면 코드(frontend/src의 .ts와 .tsx, 주석 제외)의 글 전부. 서버에서는 화면으로 가는 글이 사는 곳(backend/app의 routers, services, deps.py와
복구 전에 연 화면을 거절하는 문장이 든 core/restore_mark.py)의 문자열 전부(F25-u부터: 거절 문장과 안내 문장도 같은 낱말로 적는다). 독스트링은 보지 않는다.
보지 않는 곳: 터미널 도구와 복구 도구의 글(backend/app의 core의 나머지와 맨 위의 도구 파일들).
뜻이 다른 줄(학생이 그림을 지운 곳 같은 것)과 화면에 보이지 않는 글(AI에 보내는 지시문, 접속기록의 내용 글, 서버 기록)은 KEEP과 SERVER_KEEP에 까닭과 함께 적는다."""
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
    r"|없[애앴앨앤]|떼기|되돌[렸려]"
)
# 서버의 글에서 더 보는 말(OLD_WORDS가 '받다'를 좁게 보아서 따로 적는다): 받을 수 있는 모델, 받지 않은 모델, 먼저 받으세요
SERVER_OLD = re.compile(r"받[^.]{0,12}모델|먼저 받으세요")
# 옛말의 글자가 들어 있지만 다른 낱말인 것. 어느 파일에서나 빼고 본다
OTHER_WORDS = ("새로고침", "줄바꿈")

# 서버 코드에서 그대로 두는 글: (파일, 글, 까닭)
SERVER_KEEP = [
    ("backend/app/services/assistant.py", "상담사의 판단을 학생의 말로 바꾸지 않습니다", "AI에 보내는 지시문이다(화면에 보이지 않는다)"),
    ("backend/app/routers/exports.py", " 안 올린 줄만", "접속기록에 남는 내용 글이다"),
    ("backend/app/routers/exports.py", "지움", "접속기록에 남는 내용 글이다"),
    ("backend/app/routers/exports.py", " 양식 고침", "접속기록에 남는 내용 글이다"),
    ("backend/app/services/stt.py", "음성 인식 모델을 올렸습니다", "서버 기록(log)에 남는 글이다"),
]
SERVER_FILES = ("routers", "services", "deps.py", "core/restore_mark.py")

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


def server_offenders(source: str, keep: list[str]) -> list[int]:
    """서버 코드 한 파일에서 옛말이 든 문자열의 줄 번호. 독스트링은 보지 않고, keep의 글과 OTHER_WORDS는 빼고 본다"""
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    found = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in docstrings:
            continue
        rest = node.value
        for phrase in [*keep, *OTHER_WORDS]:
            rest = rest.replace(phrase, "")
        if OLD_WORDS.search(rest) or SERVER_OLD.search(rest):
            found.add(node.lineno)
    return sorted(found)


def server_paths() -> list[Path]:
    paths = []
    for name in SERVER_FILES:
        path = ROOT / "backend" / "app" / name
        paths += sorted(path.rglob("*.py")) if path.is_dir() else [path]
    return paths


def test_screen_text_uses_one_word_per_action():
    found = []
    for path in sorted((ROOT / "frontend" / "src").rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        rel = path.relative_to(ROOT).as_posix()
        for no, line in screen_offenders(path.read_text(encoding="utf-8"), [phrase for name, phrase, _why in KEEP if name == rel]):
            found.append(f"{rel}:{no}: {line[:120]}")
    for path in server_paths():
        rel = path.relative_to(ROOT).as_posix()
        for no in server_offenders(path.read_text(encoding="utf-8"), [phrase for name, phrase, _why in SERVER_KEEP if name == rel]):
            found.append(f"{rel}:{no}: 서버가 화면으로 보내는 글")
    assert not found, "화면의 글은 삭제, 변경, 수정, 업로드, 다운로드, 복원으로 적는다(뜻이 다른 줄은 KEEP이나 SERVER_KEEP에):\n" + "\n".join(found)


def test_every_kept_phrase_is_still_there():
    """KEEP과 SERVER_KEEP의 줄이 사라졌으면 표에서도 뺀다(쓰이지 않는 예외가 남지 않게)"""
    gone = [f"{name}: {phrase}" for name, phrase, _why in [*KEEP, *SERVER_KEEP] if phrase not in (ROOT / name).read_text(encoding="utf-8")]
    assert not gone, "KEEP이나 SERVER_KEEP에 적힌 글이 그 파일에 없다:\n" + "\n".join(gone)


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
        '<button type="button" className="line-button" onClick={dropPin}>PIN 없애기</button>',   # 18 옆 버튼이 '변경'인 자리의 없애기
        '<button type="button" className="link-button" onClick={() => clear(part)}>떼기</button>',   # 19 붙인 그림을 떼는 일
        'throw new ApiError(409, "이음노트를 백업 때로 되돌렸습니다.")',                   # 20 백업으로 되돌린 일
        '<p>이 학생의 기록이 없습니다. 없는 검사는 실시한 뒤에 볼 수 있습니다.</p>',       # 21 '없다'는 지나친다
    ])
    assert [no for no, _ in screen_offenders(sample, ["지우개"])] == [1, 2, 3, 4, 5, 8, 9, 10, 12, 13, 14, 15, 18, 19, 20]
    assert [no for no, _ in screen_offenders(sample, [])] == [1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 14, 15, 18, 19, 20]
    server = "\n".join([
        '"""독스트링의 채울 줄은 지나친다"""',
        'A = f"{name} 모델을 받는 중… (1GB)"',            # 2 진행 글
        'B = "모델 다운로드 중…"',
        'C = "확정한 축어록은 지울 수 없습니다."',         # 4 거절 문장
        'D = f"{name} 모델을 받았습니다."',                # 5 상태 글
        'E = ["나이스에 올린 줄", 1, "채울 줄", 2]',       # 6 칸 이름
        'F = "화면을 새로고침한 뒤 다시 저장해 주세요."',  # 다른 낱말(새로고침)은 지나친다
        'G = "이름에 줄바꿈 같은 글자가 섞여 있습니다."',  # 다른 낱말(줄바꿈)은 지나친다
        'H = f"{label} 양식 고침"',                        # 9 KEEP에 적지 않으면 잡는다
        'I = "양식을 다운로드해 채워 주세요."',
        'J = "아직 받지 않은 모델입니다. 먼저 받으세요."',  # 11 받는 것이 모델(말의 순서가 반대)
        'K = "코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요."',   # 학생이 코드를 받는 일은 지나친다
        'L = "없앨 PIN이 없습니다."',                       # 13 없애는 일
        'M = "이음노트를 백업 때로 되돌려 이 화면에서는 저장할 수 없습니다."',   # 14 백업으로 되돌린 일
    ])
    assert server_offenders(server, []) == [2, 4, 5, 6, 9, 11, 13, 14]
    assert server_offenders(server, [" 양식 고침"]) == [2, 4, 5, 6, 11, 13, 14]
