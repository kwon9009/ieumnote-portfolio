# 리눅스 서버에 배포하기

Ubuntu 22.04나 24.04 서버 한 대에 이음노트를 설치하는 스크립트입니다. 상담사 PC에 설치하는 방법은 [windows/README.md](windows/README.md)에 있습니다.

- 외부 요청은 Caddy(HTTPS)가 받아 uvicorn(8000번 포트)으로 넘깁니다. 빌드한 화면도 FastAPI가 함께 내보냅니다.
- 코드는 `/opt/ieumnote`, 데이터는 `/var/lib/ieumnote`에 있습니다.
- SSH는 Tailscale로만 접속하고, 외부에는 80번과 443번 포트만 엽니다.

시연용 구성이라 가상 데이터만 넣고, 화면 위에 '베타 테스트' 표시가 보입니다.

| 파일 | 하는 일 |
|---|---|
| `install.sh` | 처음 설치. 다시 실행하면 끝난 단계는 건너뜁니다 |
| `update.sh` | 새 코드 반영. 백업한 뒤 마이그레이션하는 동안만 서비스를 멈춥니다 |
| `tailscale.sh`, `firewall.sh` | 관리용 접속을 Tailscale로 옮기고 나머지 포트를 닫습니다 |
| `data_key.sh`, `engine.sh`, `caddyfile.sh` | 위의 스크립트가 함께 쓰는 함수 (암호화 키, AI 엔진, Caddy 설정) |
| `ieumnote.service` | systemd 서비스 |

## 설치

서버의 22, 80, 443번 포트를 열고, 도메인의 A 레코드가 서버 IP를 가리키게 합니다.

```bash
scp deploy/install.sh root@<서버 IP>:
ssh root@<서버 IP>
REPO=git@github.com:<계정>/<저장소>.git bash install.sh <도메인>
```

`www` 주소도 쓰려면 DNS에 `www` 레코드를 추가하고 도메인 뒤에 `www`를 붙입니다.

처음에는 배포 키를 보여 주고 멈춥니다. GitHub 저장소의 Settings, Deploy keys에 읽기 전용으로 등록한 뒤 같은 명령을 다시 실행합니다.

설치가 끝나면 접속 경로를 옮깁니다. `firewall.sh`는 Tailscale로 접속한 창에서만 실행됩니다.

```bash
bash /opt/ieumnote/deploy/tailscale.sh
bash /opt/ieumnote/deploy/firewall.sh
```

## 업데이트

```bash
bash /opt/ieumnote/deploy/update.sh
```

백업에 실패하면 서비스를 멈추지 않고 끝납니다. 마이그레이션에서 멈추면 서비스가 꺼진 상태이므로, 오류를 고친 뒤 같은 명령을 다시 실행합니다.

## 운영

관리 명령은 `/opt/ieumnote/backend`에서 서비스 계정으로 실행합니다.

```bash
cd /opt/ieumnote/backend
run() { runuser -u ieumnote -- env HOME=/var/lib/ieumnote .venv/bin/python -m "$@"; }
```

| 할 일 | 명령 |
|---|---|
| 가상 데이터 다시 넣기 | `run app.seed` |
| 음성 인식 모델 받기 | `run app.model_cli stt small --select` |
| AI 도우미 모델 받기 | `run app.model_cli llm light --select` |
| 고른 모델 보기 | `run app.model_cli show` |
| 백업 | `run app.backup` (하루 한 번은 자동) |
| 복원 | `run app.restore`(목록), `run app.restore "<백업 파일>"`(미리 보기). 미리 보기 끝에 나온 명령으로 복원합니다 |
| 암호화 점검 | `run app.check_encryption` |
| 접속기록 점검 | `run app.audit_report 2026-11` |
| 서버 기록 | `journalctl -u ieumnote -f` |

모델을 바꾼 뒤에는 `systemctl restart ieumnote`로 서비스를 다시 켭니다. 복원하기 전에는 `systemctl stop ieumnote`로 먼저 끕니다.

**암호화 키**: `/opt/ieumnote/backend/.env`의 `DATA_KEY`가 있어야 DB와 백업을 읽을 수 있습니다. 서버를 옮길 때 함께 옮깁니다.

**키를 잃었을 때**: 기존 데이터는 복구할 수 없습니다. 서비스를 멈추고 `/var/lib/ieumnote`의 `ieumnote.db`, `seeded-at`, `backups`를 지운 다음, `.env`의 `DATA_KEY=` 뒤를 비우고 `install.sh`를 다시 실행합니다.

**도메인 변경**: DNS를 바꾼 뒤 `bash /opt/ieumnote/deploy/install.sh <도메인>`을 실행합니다.

## 문제 해결

| 증상 | 확인할 것 |
|---|---|
| `$'\r': command not found` | Windows에서 줄 끝이 바뀐 경우입니다. `sed -i 's/\r$//' install.sh`로 고칩니다 |
| 서비스가 켜지지 않음 | `journalctl -u ieumnote -n 50` |
| HTTPS로 접속되지 않음 | DNS가 서버 IP를 가리키는지, 80번과 443번 포트가 열렸는지, `journalctl -u caddy -n 30` |
| 로그인이 429로 거절됨 | 같은 이메일로 10번 틀리면 15분 동안 잠깁니다 |
