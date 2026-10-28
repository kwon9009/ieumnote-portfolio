# 글꼴 (프로젝트 안에 둔 이유 · 출처)

학교 PC는 인터넷이 막혀 있을 수 있고, 화면이 밖으로 요청을 보내지 않게 하려고(P5) 글꼴을 프로젝트 안에 둔다.

| 글꼴 | 용도(index.css) | 출처 | 사용권 |
|---|---|---|---|
| 고운바탕 Regular · Bold | `--font-note` (사람이 쓴 글 — 상담일지 · 학생의 말 · 메모, 로고, 학생 검사 화면) | github.com/google/fonts `ofl/gowunbatang` | SIL OFL 1.1 — `OFL-GowunBatang.txt` |
| 고운돋움 Regular | `--font-ui` (메뉴 · 단추 · 제목 · 숫자 · 학생 코드) | github.com/google/fonts `ofl/gowundodum` | SIL OFL 1.1 — `OFL-GowunDodum.txt` |
| 나눔펜스크립트 Regular | `--font-hand` (지금 쓰는 곳 없음 — F4-3, 시연 자료와 맞추려 둠) | github.com/google/fonts `ofl/nanumpenscript` | SIL OFL 1.1 — `OFL-NanumPenScript.txt` |

원본 TTF(7~8MB)를 fontTools로 **한글 전체(가~힣 11,172자) + 자모 + 기본 라틴 · 문장 부호 · 화살표 · 수학 기호**만 남겨 woff2로 바꿨다(각 0.4~0.5MB).
다시 만들려면: `pip install fonttools brotli` 뒤
`python -m fontTools.subset 원본.ttf --output-file=이름.woff2 --flavor=woff2 --unicodes="U+0000-00FF,U+2000-206F,U+2190-21FF,U+2200-22FF,U+25A0-25FF,U+3000-303F,U+3131-318E,U+AC00-D7A3,U+FF00-FFEF" --layout-features='*' --no-hinting`
