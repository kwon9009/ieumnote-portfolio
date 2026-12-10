"""화면 코드(.ts, .tsx)에서 주석을 걷어 내는 함수. 글 규칙 테스트 둘(test_text_style.py, test_action_terms.py)이 함께 쓴다 (F25-t).
전에는 정규식 하나로 '/*'부터 '*/'까지를 지웠는데, 문자열 속의 '/*'(파일 고르기 칸의 accept="image/*")도 주석의 시작으로 읽어
그 뒤의 진짜 주석 끝까지 코드 수십 줄이 검사에서 빠졌다(두 파일의 50줄, 2026-12-10에 고장 실험으로 찾음. 빠져 있던 줄에 어긋난 글은 없었다).
지금은 글자를 하나씩 읽으며 문자열 안팎을 가린다: 문자열 안의 '/*'와 '//'는 주석이 아니다."""


def ts_lines_without_comments(text: str) -> list[str]:
    """주석을 걷어 낸 줄들. 줄 수와 줄 번호는 그대로다(여러 줄 주석은 빈 줄로 남긴다)"""
    out: list[str] = []
    i, n = 0, len(text)
    quote = ""   # 지금 들어와 있는 문자열의 따옴표. 빈 글자면 문자열 밖
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if quote:
            out.append(ch)
            if ch == "\\" and nxt:   # 문자열 안에서 역슬래시 다음 글자는 그대로 넘긴다(\" 같은 것)
                out.append(nxt)
                i += 2
                continue
            if ch == quote or (quote != "`" and ch == "\n"):   # 작은따옴표와 큰따옴표 문자열은 줄을 넘지 않는다(화면 글 속의 홑따옴표 하나가 뒤를 다 삼키지 않게)
                quote = ""
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append("\n" * text.count("\n", i, end))
            i = end
            continue
        if ch in "'\"`":
            quote = ch
        out.append(ch)
        i += 1
    return "".join(out).split("\n")
