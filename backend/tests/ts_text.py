"""TypeScript 코드에서 주석을 지우는 함수. 화면 문구를 확인하는 테스트들이 함께 쓴다.

문자열 안의 '/*'(accept="image/*")는 주석의 시작이 아니다.
"""


def ts_lines_without_comments(text: str) -> list[str]:
    """주석을 지운 줄들. 줄 번호는 그대로다."""
    out: list[str] = []
    i, n = 0, len(text)
    quote = ""  # 지금 읽고 있는 문자열의 따옴표. 문자열 밖이면 빈 글자
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if quote:
            out.append(ch)
            if ch == "\\" and nxt:
                out.append(nxt)
                i += 2
                continue
            # 작은따옴표와 큰따옴표 문자열은 한 줄 안에서 끝난다
            if ch == quote or (quote != "`" and ch == "\n"):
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
