# 글꼴

학교 PC는 인터넷이 막혀 있을 수 있어 글꼴을 함께 배포합니다. 라이선스는 모두 SIL Open Font License 1.1입니다.

| 글꼴 | 쓰는 곳 | 출처 | 라이선스 전문 |
|---|---|---|---|
| Pretendard 가변 글꼴 | 상담사 화면, 인쇄물 | [orioncactus/pretendard](https://github.com/orioncactus/pretendard) v1.3.9 | `OFL-Pretendard.txt` |
| 고운바탕 Regular, Bold | 학생 검사 화면의 문항, 로고 | [google/fonts](https://github.com/google/fonts/tree/main/ofl/gowunbatang) | `OFL-GowunBatang.txt` |
| 고운돋움 Regular | 학생 검사 화면의 버튼과 안내 | [google/fonts](https://github.com/google/fonts/tree/main/ofl/gowundodum) | `OFL-GowunDodum.txt` |

Pretendard는 배포본 그대로입니다. 고운바탕과 고운돋움은 한글과 기본 기호만 남겨 줄였습니다.

```
pip install fonttools brotli
python -m fontTools.subset GowunBatang-Regular.ttf --output-file=GowunBatang-Regular.woff2 --flavor=woff2 --no-hinting --layout-features='*' --unicodes="U+0000-00FF,U+2000-206F,U+2190-21FF,U+2200-22FF,U+25A0-25FF,U+3000-303F,U+3131-318E,U+AC00-D7A3,U+FF00-FFEF"
```
