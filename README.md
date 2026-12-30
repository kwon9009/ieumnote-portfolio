# 이음노트

학교 상담사를 위한 상담 기록과 심리검사 관리 웹 앱입니다.

체험판: https://ieumnote.cloud (가입 없이 들어갈 수 있고, 들어 있는 학교와 학생은 모두 가상입니다)

| 홈 | 학생의 케이스 |
| --- | --- |
| ![홈 화면](screenshots/home.webp) | ![케이스 화면](screenshots/case.webp) |
| **종이 검사지를 사진으로 읽은 화면** | **학생이 보는 검사 화면** |
| ![종이 검사지 판독 화면](screenshots/sheet.webp) | ![학생 검사 화면](screenshots/take.webp) |

## 소개

상담 일정, 상담일지, 심리검사, 보고 서류가 이어져 있어 한 번 적은 기록을 다시 옮겨 적지 않습니다.
학생의 상담 기록을 다루기 때문에 상담실 PC에 설치해 쓰는 것을 기본으로 했고, 음성 인식과 언어 모델도 PC 안에서 실행합니다.

## 주요 기능

| 기능 | 내용 | 코드 |
| --- | --- | --- |
| 상담 일정과 일지 | 월간 일정에서 상담일지를 바로 쓰고, 케이스별로 모아 봅니다 | [schedule.py](backend/app/routers/schedule.py), [notes.py](backend/app/routers/notes.py) |
| 심리검사 | 화면, 종이, 다른 기기, 학급 단위로 실시하고 같은 규칙으로 채점합니다 | [runs.py](backend/app/routers/runs.py), [scoring.py](backend/app/services/scoring.py) |
| 종이 검사지 판독 | 휴대폰으로 찍은 검사지에서 표시한 답을 읽습니다 | [paper.py](backend/app/services/paper.py) |
| 위기 응답 알림 | 위기 문항에 답하면 저장하는 즉시 상담사에게 알립니다. 학생 화면에는 나타나지 않습니다 | [alerts.py](backend/app/routers/alerts.py) |
| 다른 기기와 학급 실시 | 6자리 코드로 학생의 기기를 연결합니다. 학생용 토큰으로는 그 검사에 답하는 일만 할 수 있습니다 | [remote.py](backend/app/routers/remote.py), [classroom.py](backend/app/routers/classroom.py) |
| 축어록 | 상담 녹음을 글로 바꾸고, 인식이 불확실한 구간을 표시합니다 | [stt.py](backend/app/services/stt.py) |
| 상담일지 초안 | 짧은 메모를 언어 모델이 일지 형식으로 정리합니다 | [assistant.py](backend/app/services/assistant.py) |
| 서류 | 나이스 업로드 파일(xlsx), 상담관리대장, 확인서를 만들고 A4로 인쇄합니다 | [exports.py](backend/app/services/exports.py) |
| 암호화와 백업 | 상담 내용을 암호화해 저장하고, 암호화한 백업에서 복원합니다 | [encrypted_types.py](backend/app/core/encrypted_types.py), [backups.py](backend/app/core/backups.py) |

## 기술 스택

| 분류 | 사용한 것 |
| --- | --- |
| 백엔드 | Python 3.12, FastAPI, SQLAlchemy, Alembic, SQLite |
| 프론트엔드 | React 19, TypeScript, Vite |
| 영상 처리, 음성, 언어 모델 | OpenCV, faster-whisper, llama.cpp |
| 테스트와 코드 형식 | pytest, Node로 만든 브라우저 검사, ruff, oxlint, prettier |
| 배포 | Vercel(체험판), Caddy와 systemd(리눅스), Inno Setup(윈도우) |

상담실 PC 한 대에서 쓰는 프로그램이라 DB 서버 없이 SQLite를 썼습니다. 상태 관리나 UI 컴포넌트 라이브러리는 쓰지 않았습니다.

## 구조

```mermaid
%%{init: {"flowchart": {"rankSpacing": 30}}}%%
flowchart TB
  A["상담사 화면 (React)"] -->|JWT| B["FastAPI 라우터"]
  S["학생 기기"] -->|"6자리 코드, 학생용 토큰"| B
  B --> C["services<br/>채점, 판독, 서류, 음성, AI"]
  B --> D["SQLAlchemy 모델<br/>컬럼 암호화"]
  C --> D
  D --> E[("SQLite")]
  E --> F["암호화한 백업"]
```

```
backend/
  app/routers/       API
  app/services/      채점, 사진 판독, 서류, 음성 인식, AI
  app/core/          인증, 암호화, 백업과 복원, 설정
  app/models.py      테이블 21개 (한눈에 보려면 db-schema.sql)
  alembic/versions/  마이그레이션
  data/              검사 정의, 공휴일, 나이스 분류
  tests/
  vercel_app.py      체험판 서버
frontend/
  src/pages/         화면 26개
  src/components/
  src/api.ts         서버 요청
  e2e/               브라우저 검사
deploy/              리눅스 서버 설치 스크립트, 윈도우 설치 파일
```

## 개발하면서 고민한 점

### 검사지 판독에 딥러닝을 쓰지 않은 이유

검사지는 앱이 직접 인쇄하므로 동그라미의 위치를 이미 알고 있습니다. 그래서 모델을 학습하는 대신 네 귀퉁이의 ArUco 마커로 원근을 되돌리고, 동그라미 안에 어두운 픽셀이 얼마나 있는지 같은 줄의 다른 칸과 비교했습니다.
표시가 없거나 두 칸 이상이면 답을 고르지 않고 상담사에게 넘깁니다. 검사지 그림을 돌리고, 흐리게 하고, 한쪽을 어둡게 해서 시험했을 때는 모두 맞게 읽었습니다. 그림자 경계가 보기 칸을 지나가면 전부 상담사에게 넘어가는데, 이 부분은 아직 고치지 못했습니다.

### 서버가 여러 대일 때 사라지는 기록

체험판을 Vercel에 올리니 방금 쓴 메모가 보였다 안 보였다 했습니다. 서버 인스턴스가 여러 개 켜지고 SQLite 파일도 인스턴스마다 따로 있었기 때문입니다. 외부 DB를 붙이는 대신 방문자마다 DB를 하나씩 주고, 암호화한 DB를 브라우저가 보관하다가 요청에 실어 보내게 했습니다([visitors.py](backend/app/core/visitors.py), [visitor.ts](frontend/src/visitor.ts)).

그 뒤에도 휴대폰 세 대가 함께 검사에 답하면 DB가 갈라져 한 명의 답만 남았습니다. 트리거로 행마다 수정 시각을 남기고, 갈라진 DB가 만나면 행별로 나중 값을 남겨 합치게 했습니다([merging.py](backend/app/core/merging.py)). 배포한 사이트에서 세 대씩 세 번 해 보니 남은 답이 9개 중 3개에서 9개로 늘었습니다.

### 언어 모델이 지어낸 내용

상담일지 초안에 메모에 없던 상담 계획이 들어가거나, 상담사가 관찰한 내용이 학생이 한 말로 바뀌곤 했습니다. 지어내지 말라고 지시해도 계속 나와서, 모델이 쓰는 양식에서 '다음 계획' 칸을 없애고 지난 상담 기록도 함께 보내지 않게 했습니다. 이름은 모델에 보내기 전에 가리고, 초안은 상담사가 확인해 저장해야 기록이 됩니다.

### 잠금과 작성 중인 글

자리를 비우면 화면이 잠겨야 하지만, 로그인 화면으로 보내면 쓰던 상담일지가 사라집니다. 화면은 그대로 두고 그 위에 불투명한 잠금 창을 덮은 다음, 다시 로그인하면 이어서 쓸 수 있게 했습니다([SessionExpired.tsx](frontend/src/components/SessionExpired.tsx)).

## 실행

Python 3.12와 Node 22 이상이 필요합니다. 아래는 PowerShell 기준입니다.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
```

아래 명령을 두 번 실행해 나온 값을 `.env`의 `JWT_SECRET`과 `DATA_KEY`에 하나씩 넣습니다.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```powershell
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

다른 터미널에서 화면을 실행합니다.

```powershell
cd frontend
npm ci
npm run dev
```

http://localhost:5173 에서 `seoyeon@school.kr` / `maum1234!`로 로그인합니다. API 문서는 http://localhost:8000/docs 에 있습니다.
음성 인식과 언어 모델은 따로 받아야 하며, 방법은 [backend/.env.example](backend/.env.example)에 있습니다.

## 테스트

```powershell
cd backend
pytest
ruff check .
```

- 서버 테스트 975개: 채점, 권한, 암호화, 백업과 복원, 마이그레이션, 서류
- 브라우저 검사 16가지: 상담사의 하루 업무, 인쇄물의 배치, 화면 넘침과 글자 대비 ([frontend/e2e](frontend/e2e/README.md))

## 배포

- Vercel(체험판): 저장소를 연결하고 환경변수 `JWT_SECRET`을 넣으면 `vercel.json`대로 배포됩니다. 음성 인식과 상담일지 초안은 동작하지 않습니다.
- 리눅스 서버: [deploy/README.md](deploy/README.md)
- 윈도우 설치 파일: [deploy/windows/README.md](deploy/windows/README.md)

## 한계

- 실제 학교에서 학생에게 사용한 적이 없습니다. 모두 가상 데이터로 확인했습니다.
- 사진 판독은 앱이 인쇄한 검사지만 읽습니다. 실제 종이를 휴대폰으로 찍은 사진의 정확도는 아직 재지 않았습니다.
- 검사 결과는 선별 참고용이며 진단이 아닙니다. PHQ-A, CATS-2, PC-PTSD-5의 한국어 문항은 원문을 직접 번역한 것이라 국내에서 타당화되지 않았습니다.
- 이름, 학년, 반, 번호는 검색과 정렬에 쓰기 때문에 암호화하지 않습니다. 디스크 암호화(BitLocker)를 함께 쓰는 것을 전제로 합니다.

## 만든 방식

2026년 10월 6일부터 12월 11일까지 만들고, 12월 말에 체험판을 더했습니다.
처음 2주(로그인, 학생 목록, 케이스 화면, 상담일지)는 개념을 익히며 직접 코드를 썼습니다. 10월 20일부터는 AI 코딩 도구가 코드를 쓰고, 저는 무엇을 왜 만들지 정하고, 화면을 직접 써 보며 고칠 점을 찾고, 변경 내용을 검토해 커밋했습니다.

## 라이선스

코드에는 라이선스를 붙이지 않았습니다. 글꼴은 [SIL Open Font License](frontend/public/fonts)를 따르고, 검사 문항의 출처와 사용 조건은 각 [정의 파일](backend/data/assessments)의 `license_note`에 있습니다.
