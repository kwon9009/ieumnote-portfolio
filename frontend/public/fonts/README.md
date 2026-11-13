# 글꼴 (프로젝트 안에 둔 이유 · 출처)

학교 PC는 인터넷이 막혀 있을 수 있고, 화면이 밖으로 요청을 보내지 않게 하려고(P5) 글꼴을 프로젝트 안에 둔다.

| 글꼴 | 용도(index.css) | 출처 | 사용권 |
|---|---|---|---|
| 고운바탕 Regular, Bold | 학생 검사 화면의 `--font-note`(문항 글)와 로고. 상담사 화면과 인쇄물은 F22-e부터 Pretendard다 | github.com/google/fonts `ofl/gowunbatang` | SIL OFL 1.1, `OFL-GowunBatang.txt` |
| 고운돋움 Regular | 학생 검사 화면의 `--font-ui`(버튼과 안내 글). 상담사 화면과 인쇄물은 F22-e부터 Pretendard다 | github.com/google/fonts `ofl/gowundodum` | SIL OFL 1.1, `OFL-GowunDodum.txt` |
| 나눔펜스크립트 Regular | `--font-hand` (지금 쓰는 곳 없음 — F4-3, 시연 자료와 맞추려 둠) | github.com/google/fonts `ofl/nanumpenscript` | SIL OFL 1.1 — `OFL-NanumPenScript.txt` |
| Pretendard 가변 글꼴(굵기 100부터 900) | 상담사 화면과 인쇄물의 글꼴(F22-e). 로그인과 잠금 창, 검사지와 서류와 기록지도 같다. 학생 검사 화면과 로고는 위의 고운돋움과 고운바탕 그대로 | github.com/orioncactus/pretendard v1.3.9의 `PretendardVariable.woff2`(jsDelivr 사본에서 받음) | SIL OFL 1.1, `OFL-Pretendard.txt` |

원본 TTF(7~8MB)를 fontTools로 **한글 전체(가~힣 11,172자) + 자모 + 기본 라틴 · 문장 부호 · 화살표 · 수학 기호**만 남겨 woff2로 바꿨다(각 0.4~0.5MB).
다시 만들려면: `pip install fonttools brotli` 뒤
`python -m fontTools.subset 원본.ttf --output-file=이름.woff2 --flavor=woff2 --unicodes="U+0000-00FF,U+2000-206F,U+2190-21FF,U+2200-22FF,U+25A0-25FF,U+3000-303F,U+3131-318E,U+AC00-D7A3,U+FF00-FFEF" --layout-features='*' --no-hinting`

Pretendard는 받은 파일 그대로 둔다(2,057,688바이트, sha256 `9599f12fd42fc0bce1cd50b47a0c022e108d7aa64dd0d1bb0ed44f3282d900b4`). 줄이지 않았으므로 원본과 해시로 대조할 수 있다.
인쇄물도 Pretendard로 찍는다(결정 107, 요구 사항 2026-11-13: 행정 서류다). 화면과 인쇄가 같은 글꼴이라 인쇄하는 순간에 글꼴을 새로 받는 일이 없다. 손으로 적는 빈칸과 표시 칸은 밑줄 글자나 네모 글자가 아니라 mm로 그린 선과 상자다(글꼴마다 그 글자의 폭이 달라서).
