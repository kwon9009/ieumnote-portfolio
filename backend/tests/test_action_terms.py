"""화면과 서버 문구에서 같은 일을 같은 낱말로 적었는지 확인한다."""

import ast
import re
from pathlib import Path

from ts_text import ts_lines_without_comments

ROOT = Path(__file__).resolve().parents[2]
# 화면에서 쓰지 않는 말
OLD_WORDS = re.compile(
    r"지[우웠울워운웁움]|바[꾸꿨꿀꿔꾼꿉꿈]|고[치쳤칠쳐친칩침]|올[리렸린려릴립]|내려받|받기|받는 중|받은 모델"
    r"|(?:모델|파일|목록|상태|양식)[은는이가을를]?[^.]{0,24}받|하나를 받|되살|되돌릴까요|채울 줄"
    r"|없[애앴앨앤]|떼기|되돌[렸려]"
)
# 서버 문구에서 더 확인하는 말
SERVER_OLD = re.compile(r"받[^.]{0,12}모델|먼저 받으세요")
# 위의 글자가 들어 있지만 다른 낱말
OTHER_WORDS = ("새로고침", "줄바꿈")

# 그대로 두는 서버 문구. (파일, 문구, 이유)
SERVER_KEEP = [
    (
        "backend/app/services/assistant.py",
        "상담사의 판단을 학생의 말로 바꾸지 않습니다",
        "AI에 보내는 지시문이다(화면에 보이지 않는다)",
    ),
    ("backend/app/routers/exports.py", " 안 올린 줄만", "접속기록에 남는 내용 글이다"),
    ("backend/app/routers/exports.py", "지움", "접속기록에 남는 내용 글이다"),
    ("backend/app/routers/exports.py", " 양식 고침", "접속기록에 남는 내용 글이다"),
    ("backend/app/services/stt.py", "음성 인식 모델을 올렸습니다", "서버 기록(log)에 남는 글이다"),
]
SERVER_FILES = ("routers", "services", "deps.py", "core/restore_mark.py")

# 그대로 두는 화면 문구. (파일, 문구, 이유)
KEEP = [
    ("frontend/src/components/DrawingRecordForm.tsx", "지운 곳", "학생이 그림에서 지운 곳(관찰 칸의 예시)"),
]


def screen_offenders(text: str, keep: list[str]) -> list[tuple[int, str]]:
    """화면 코드에서 쓰지 않는 말이 있는 줄. (줄 번호, 내용)"""
    found = []
    for no, line in enumerate(ts_lines_without_comments(text), 1):
        rest = line
        for phrase in keep:
            rest = rest.replace(phrase, "")
        if OLD_WORDS.search(rest):
            found.append((no, line.strip()))
    return found


def server_offenders(source: str, keep: list[str]) -> list[int]:
    """서버 코드의 문자열에서 쓰지 않는 말이 있는 줄 번호."""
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
        for no, line in screen_offenders(
            path.read_text(encoding="utf-8"), [phrase for name, phrase, _why in KEEP if name == rel]
        ):
            found.append(f"{rel}:{no}: {line[:120]}")
    for path in server_paths():
        rel = path.relative_to(ROOT).as_posix()
        for no in server_offenders(
            path.read_text(encoding="utf-8"), [phrase for name, phrase, _why in SERVER_KEEP if name == rel]
        ):
            found.append(f"{rel}:{no}: 서버가 화면으로 보내는 글")
    assert not found, (
        "화면의 글은 삭제, 변경, 수정, 업로드, 다운로드, 복원으로 적는다(뜻이 다른 줄은 KEEP이나 SERVER_KEEP에):\n"
        + "\n".join(found)
    )


def test_every_kept_phrase_is_still_there():
    gone = [
        f"{name}: {phrase}"
        for name, phrase, _why in [*KEEP, *SERVER_KEEP]
        if phrase not in (ROOT / name).read_text(encoding="utf-8")
    ]
    assert not gone, "KEEP이나 SERVER_KEEP에 적힌 글이 그 파일에 없다:\n" + "\n".join(gone)


def test_the_checker_catches_old_words_but_not_comments_or_kept_phrases():
    sample = "\n".join(
        [
            '<button type="button" onClick={() => remove(row)}>축어록 지우기</button>',
            '<button type="submit">{busy ? "올리는 중…" : "업로드"}</button>',
            'if (!window.confirm("이 메모를 지울까요?")) return',
            '<p className="muted">시작 후에는 바꿀 수 없습니다</p>',
            '<p className="muted">검토해 고친 뒤 덧붙이세요</p>',
            '<button type="button">삭제</button>  // 주석의 지우기는 지나친다',
            'prepare: "A4 용지, 연필, 지우개를 준비합니다."',
            'const text = "지우개로 지운 곳"',
            '<label className="link-button">바꾸기<input type="file" accept="image/*" hidden /></label>',
            '<th>채울 줄</th><td>{"받은 모델이 없습니다"}</td>  {/* 주석 */}',
            "<p>허락을 받은 척도입니다. 새 코드를 받아 주세요.</p>",
            '<p className="muted">모델은 {pcName}에만 받고 그 안에서만 돕니다.</p>',
            'setError("상담구분 목록을 받지 못했습니다. 잠시 뒤 다시 눌러 주세요.")',
            "<p>모델이 아직 없습니다. 축어록을 쓰려면 하나를 받으세요(인터넷 필요).</p>",
            'if (window.confirm("기본 양식으로 되돌릴까요?")) reset()',
            "<p>목록은 그대로입니다. 연결이 끊겨 새 알림을 받지 못하고 있습니다.</p>",
            "<p>저장하지 않았습니다. 나가면 적은 내용이 사라집니다. 나갈까요?</p>",
            '<button type="button" className="line-button" onClick={dropPin}>PIN 없애기</button>',
            '<button type="button" className="link-button" onClick={() => clear(part)}>떼기</button>',
            'throw new ApiError(409, "이음노트를 백업 때로 되돌렸습니다.")',
            "<p>이 학생의 기록이 없습니다. 없는 검사는 실시한 뒤에 볼 수 있습니다.</p>",
        ]
    )
    assert [no for no, _ in screen_offenders(sample, ["지우개"])] == [
        1,
        2,
        3,
        4,
        5,
        8,
        9,
        10,
        12,
        13,
        14,
        15,
        18,
        19,
        20,
    ]
    assert [no for no, _ in screen_offenders(sample, [])] == [1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 14, 15, 18, 19, 20]
    server = "\n".join(
        [
            '"""독스트링의 채울 줄은 지나친다"""',
            'A = f"{name} 모델을 받는 중… (1GB)"',
            'B = "모델 다운로드 중…"',
            'C = "확정한 축어록은 지울 수 없습니다."',
            'D = f"{name} 모델을 받았습니다."',
            'E = ["나이스에 올린 줄", 1, "채울 줄", 2]',
            'F = "화면을 새로고침한 뒤 다시 저장해 주세요."',
            'G = "이름에 줄바꿈 같은 글자가 섞여 있습니다."',
            'H = f"{label} 양식 고침"',
            'I = "양식을 다운로드해 채워 주세요."',
            'J = "아직 받지 않은 모델입니다. 먼저 받으세요."',
            'K = "코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요."',
            'L = "없앨 PIN이 없습니다."',
            'M = "이음노트를 백업 때로 되돌려 이 화면에서는 저장할 수 없습니다."',
        ]
    )
    assert server_offenders(server, []) == [2, 4, 5, 6, 9, 11, 13, 14]
    assert server_offenders(server, [" 양식 고침"]) == [2, 4, 5, 6, 11, 13, 14]
