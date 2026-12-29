# 리눅스 서버에 올리기

Ubuntu 22.04나 24.04 서버 한 대에 이음노트를 올리는 스크립트입니다. 상담사 PC에 까는 설치형은 [windows/README.md](windows/README.md), Vercel 체험판은 [맨 위 README](../README.md)에 있습니다.
가상 데이터만 올립니다. 화면 위쪽에 '베타 테스트' 표시가 늘 보입니다.

```
인터넷      443  Caddy(HTTPS, 인증서 자동)  8000 uvicorn(FastAPI: /api와 빌드한 화면)  /var/lib/ieumnote/ieumnote.db
관리자 PC   Tailscale 안에서만 ssh            코드: /opt/ieumnote
```

| 파일 | 하는 일 |
|---|---|
| `install.sh` | 패키지, 서비스 계정, 저장소, 빌드, 설정, DB, 모델, 서비스, HTTPS까지 여덟 단계. 여러 번 돌려도 이미 된 단계는 건너뜁니다 |
| `update.sh` | 새 코드 반영. 설정 확인과 백업을 먼저 하고, DB 구조를 바꾸는 동안만 서비스를 멈춥니다 |
| `tailscale.sh`, `firewall.sh` | 관리 접속을 Tailscale 안으로 옮기고 공개 포트를 80과 443만 남깁니다 |
| `data_key.sh` | 암호화 키를 만듭니다. 이미 암호화된 DB가 있으면 새 키를 만들지 않고 멈춥니다 |
| `caddyfile.sh`, `Caddyfile`, `Caddyfile.www` | 도메인을 넣은 Caddy 설정을 찍어 냅니다 |
| `engine.sh` | AI 엔진(llama.cpp 서버)을 받아 지문(SHA-256)을 대조하고 풉니다 |
| `ieumnote.service` | systemd 서비스. 코드는 읽기만, 쓸 수 있는 폴더는 `/var/lib/ieumnote` 하나입니다 |

## 1. 준비

- 서버의 공인 IP와 관리자 계정, 방화벽에서 연 22, 80, 443 포트
- 도메인의 A 레코드: 이름 `@`, 값은 서버 IP. `www` 주소도 받으려면 이름 `www`로 하나 더
- 저장소가 비공개면 읽기 전용 배포 키를 등록할 수 있는 GitHub 계정

## 2. 설치

PC에서 설치 스크립트를 보내고 서버에 접속합니다.

```
scp deploy/install.sh root@<서버 IP>:
ssh root@<서버 IP>
```

서버에서 돌립니다. `REPO`에는 이 저장소의 SSH 주소를 넣습니다. 끝의 `www`는 www 레코드를 넣었을 때만 붙입니다.

```
sed -i 's/\r$//' install.sh
REPO=git@github.com:<계정>/<저장소>.git bash install.sh <도메인> www
```

처음에는 3단계에서 공개 키 한 줄을 보여 주고 멈춥니다. GitHub 저장소의 Settings, Deploy keys에 읽기 전용으로 등록하고 같은 명령을 다시 돌립니다. 6단계에서 가상 계정의 비밀번호를 정합니다.

## 3. 관리 접속 옮기기와 포트 닫기

```
bash /opt/ieumnote/deploy/tailscale.sh
```

PC에서 `ssh root@ieumnote`로 들어와지는지 본 뒤, 그 창에서 공개 포트를 닫습니다. Tailscale로 들어온 창이 아니면 스크립트가 스스로 멈춥니다.

```
bash /opt/ieumnote/deploy/firewall.sh
```

## 4. 새 코드 반영

PC에서 push한 뒤 서버에서 한 줄입니다.

```
bash /opt/ieumnote/deploy/update.sh
```

설정을 읽지 못하거나 백업에 실패하면 서비스를 끄기 전에 멈추고 옛 판이 그대로 돕니다. DB 구조에서 멈췄을 때만 서비스가 꺼진 채이니 오류를 고치고 같은 명령을 다시 돌립니다.

## 5. 운영

아래 명령에서 `<실행>`은 다음 줄을 줄여 쓴 것입니다.

```
cd /opt/ieumnote/backend && runuser -u ieumnote -- env HOME=/var/lib/ieumnote .venv/bin/python
```

| 할 일 | 명령 |
|---|---|
| 상태와 기록 | `systemctl status ieumnote`, `journalctl -u ieumnote -f` |
| 다시 켜기 | `systemctl restart ieumnote` |
| **시연 데이터 초기화** | `<실행> -m app.seed`. 표를 비우고 가상 데이터를 다시 넣습니다 |
| **모델** | 지금 고른 모델: `<실행> -m app.model_cli show`. 음성 인식: `<실행> -m app.model_cli stt small --select`(0.5GB, 더 정확한 것은 `turbo`). AI 도우미: `<실행> -m app.model_cli llm light --select`(1.1GB, 더 나은 것은 `balanced`). 바꾼 뒤 서비스를 다시 켭니다 |
| 백업 지금 하나 | `<실행> -m app.backup`. 하루 한 번은 저절로 만들어집니다(`/var/lib/ieumnote/backups`, 암호문) |
| 백업에서 복원 | `<실행> -m app.restore`(목록), 끝에 `"<백업 파일>"`을 붙이면 미리 보기. 서비스를 멈추고 미리 보기 끝에 나온 명령을 돌린 뒤 다시 켭니다 |
| 암호화 점검 | `<실행> -m app.check_encryption`. 값은 찍지 않습니다 |
| 접속기록 월간 점검 | `<실행> -m app.audit_report 2026-11` |

**도메인**: 주소 설정은 `/etc/caddy/Caddyfile` 한 곳에 있습니다. 도메인을 바꾸려면 DNS를 먼저 맞추고 `bash /opt/ieumnote/deploy/install.sh <도메인>`을 다시 돌립니다. `update.sh`는 이 파일을 건드리지 않습니다.

**암호화 키**: `/opt/ieumnote/backend/.env`의 `DATA_KEY`는 DB와 짝입니다. 바꾸거나 지우면 그 DB와 백업을 열 수 없습니다. DB를 다른 서버로 옮기면 이 값도 같이 옮깁니다.

**키를 잃었을 때**: 가상 데이터뿐이면 새로 만듭니다. 서비스를 멈추고 `/var/lib/ieumnote`의 `ieumnote.db`, `seeded-at`, `backups` 폴더를 지운 다음 `.env`의 `DATA_KEY=` 뒤를 비우고 `install.sh`를 다시 돌립니다.

## 6. 막히면

| 증상 | 볼 곳 |
|---|---|
| `$'\r': command not found` | 윈도우에서 줄 끝이 바뀐 것입니다. `sed -i 's/\r$//' install.sh` 뒤 다시 |
| 서비스가 뜨지 않음 | `journalctl -u ieumnote -n 50`. 시작 검사가 멈춘 것이면 문장 안에 고칠 명령이 적혀 있습니다 |
| https가 열리지 않음 | `nslookup <도메인>`이 서버 IP를 내는지, 80과 443이 열렸는지, `journalctl -u caddy -n 30`. DNS를 늦게 맞췄으면 `systemctl restart caddy` |
| 로그인이 429 | 같은 이메일로 열 번 틀리면 15분 잠깁니다. `systemctl restart ieumnote`로 바로 풀립니다 |
| 복원이 '서버가 켜져 있거나 다른 복구가 도는 중입니다'로 멈춤 | `systemctl stop ieumnote` 먼저 |
