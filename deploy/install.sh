#!/usr/bin/env bash
# 이음노트 시연 서버 설치 — Ubuntu 22.04 · 24.04, root로. 다시 돌려도 된다(이미 된 단계는 건너뛴다).
#
#   REPO=git@github.com:계정/저장소.git     처음 설치할 때 아래 명령 앞에 붙인다(받을 저장소)
#   bash install.sh ieumnote.example.kr     도메인이 있으면 HTTPS(Let's Encrypt)까지 자동
#   bash install.sh ieumnote.example.kr www www.도메인으로 들어와도 받는다(원 도메인으로 넘긴다). DNS에 www A 레코드를 넣은 때만
#   bash install.sh                         도메인 없이 http://서버IP (시험용)
#
# 하는 일 (순서대로):
#   1 패키지          python3.12 · node 24 · caddy · git
#   2 계정 · 폴더      서비스 계정 ieumnote(로그인 불가) · DB 폴더 /var/lib/ieumnote
#   3 GitHub 배포 키   읽기 전용 키를 만들어 보여 주고 멈춘다 → GitHub에 등록한 뒤 다시 실행
#   4 저장소          /opt/ieumnote 에 받는다(이미 있으면 git pull)
#   5 빌드            파이썬 패키지(.venv) · 화면(npm run build) · AI 엔진(llama.cpp 서버, deploy/engine.sh — 올라마 불필요)
#   6 설정            backend/.env — 없을 때만 만든다(시연 비밀번호를 물어본다)
#   7 DB · 모델       alembic upgrade head · 가상 데이터 seed(처음 한 번만) · 음성 인식 small(0.5GB) · AI 경량(1.1GB)을 /var/lib/ieumnote/models 에
#   8 서비스 · HTTPS   systemd(ieumnote.service) · Caddy
# 방화벽(22 닫기)은 tailscale.sh → firewall.sh 로 따로 한다 — 접속이 끊길 수 있어서 여기서 자동으로 하지 않는다.
set -euo pipefail

DOMAIN="${1:-}"
WWW="${2:-}"                  # 'www'를 주면 www.도메인을 원 도메인으로 넘기는 블록을 더한다 (deploy/Caddyfile.www)
ARGS="$DOMAIN${WWW:+ $WWW}"   # 안내 문구의 '다시 실행' 명령에 받은 인자를 그대로 적는다
REPO="${REPO:-}"               # 받을 저장소의 SSH 주소. 처음 설치할 때 앞에 붙여 준다:  REPO=git@github.com:계정/저장소.git bash install.sh ...
APP_DIR=/opt/ieumnote
DATA_DIR=/var/lib/ieumnote
SVC_USER=ieumnote
KEY=/root/.ssh/ieumnote_deploy
NODE_MAJOR=24

say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

[ -z "$WWW" ] || [ "$WWW" = www ] || die "둘째 인자는 www만 됩니다(받은 값: $WWW). 예: bash $0 ieumnote.example.kr www"

[ "$(id -u)" -eq 0 ] || exec sudo REPO="$REPO" bash "$0" "$@" # 계정이 ubuntu면 스스로 sudo
[ -n "$REPO" ] || [ -d "$APP_DIR/.git" ] || die "저장소 주소가 없습니다. 예: REPO=git@github.com:계정/저장소.git bash $0 $ARGS"
# shellcheck source=/dev/null
. /etc/os-release
case "${VERSION_CODENAME:-}" in
  jammy | noble) ;;
  *) die "Ubuntu 22.04(jammy) · 24.04(noble)용입니다: ${PRETTY_NAME:-?}" ;;
esac
export DEBIAN_FRONTEND=noninteractive

wait_apt() { # 막 켠 서버는 몇 분간 자동 업데이트(cloud-init · unattended-upgrades)가 apt 잠금을 쥔다 — 끝날 때까지 기다린다(최대 10분)
  command -v cloud-init >/dev/null 2>&1 && timeout 600 cloud-init status --wait >/dev/null 2>&1 || true
  for i in $(seq 1 120); do
    fuser /var/lib/dpkg/lock-frontend /var/lib/apt/lists/lock >/dev/null 2>&1 || break
    [ "$i" -eq 1 ] && echo "자동 업데이트가 끝나길 기다리는 중(보통 1~10분)…"
    sleep 5
  done
}

say "1/8 패키지"
wait_apt
apt-get update -qq
apt-get install -y -qq ca-certificates curl gnupg git ufw sqlite3 software-properties-common unattended-upgrades libgomp1 >/dev/null   # libgomp1: AI 엔진(llama-server)의 OpenMP 런타임
timedatectl set-timezone Asia/Seoul || true

# python 3.12 — 개발 PC와 같은 판. 22.04의 기본은 3.10이라 deadsnakes PPA에서, 24.04는 기본 저장소에서
if ! python3.12 -c 'import ensurepip' >/dev/null 2>&1; then
  if [ "$VERSION_CODENAME" = jammy ]; then
    add-apt-repository -y ppa:deadsnakes/ppa >/dev/null
    apt-get update -qq
  fi
  apt-get install -y -qq python3.12 python3.12-venv >/dev/null
fi

# node 24 — 화면 빌드용(Vite 8은 node 20.19+). NodeSource apt 저장소 — 설치 스크립트(curl | bash) 대신 키와 목록만 직접 넣는다
if ! command -v node >/dev/null 2>&1 || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 22 ]; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --batch --yes --dearmor -o /etc/apt/keyrings/nodesource.gpg
  printf 'Types: deb\nURIs: https://deb.nodesource.com/node_%s.x/\nSuites: nodistro\nComponents: main\nSigned-By: /etc/apt/keyrings/nodesource.gpg\n' "$NODE_MAJOR" >/etc/apt/sources.list.d/nodesource.sources
  apt-get update -qq
  apt-get install -y -qq nodejs >/dev/null
fi

# caddy — HTTPS 자동(Let's Encrypt) 역프록시. 공식 apt 저장소(caddyserver.com/docs/install)
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' >/etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy >/dev/null
fi
echo "python $(python3.12 --version | cut -d' ' -f2) · node $(node --version) · caddy $(caddy version | cut -d' ' -f1)"

say "2/8 서비스 계정 · 폴더"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR" # DB 파일은 여기만 — 서비스가 쓸 수 있는 유일한 폴더(ieumnote.service의 ReadWritePaths)
install -d -m 0755 -o caddy -g caddy /var/log/caddy          # Caddy 접속 기록

say "3/8 GitHub 배포 키"
install -d -m 0700 /root/.ssh
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N "" -C "ieumnote-deploy@$(hostname)" -f "$KEY"
# github.com의 서버 키를 미리 적어 둔다(처음 접속에서 '진짜 GitHub인가' 묻지 않게). 값: docs.github.com → GitHub's SSH key fingerprints
grep -qs 'github.com ssh-ed25519' /root/.ssh/known_hosts || echo 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' >>/root/.ssh/known_hosts
grep -qs '^Host github.com' /root/.ssh/config || printf 'Host github.com\n  IdentityFile %s\n  IdentitiesOnly yes\n' "$KEY" >>/root/.ssh/config
chmod 600 /root/.ssh/config /root/.ssh/known_hosts
greeting=$(ssh -T -o BatchMode=yes git@github.com 2>&1 || true) # 성공해도 종료 코드가 1("shell access 없음")이라 || true
case "$greeting" in
  *"successfully authenticated"*) echo "GitHub 접속 확인: ${greeting%%!*}" ;;
  *)
    cat <<MSG

아래 공개 키 한 줄을 GitHub 저장소에 '읽기 전용 배포 키'로 등록한 뒤, 이 스크립트를 다시 실행하세요.
  github.com → ieumnote 저장소 → Settings → Deploy keys → Add deploy key
  Title: 시연 서버      Key: 아래 한 줄 전부      Allow write access: 끈 채로(기본)

$(cat "$KEY.pub")

다시 실행:  REPO=$REPO bash $0 $ARGS
MSG
    exit 1
    ;;
esac

say "4/8 저장소"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull -q --ff-only
else
  git clone -q "$REPO" "$APP_DIR"
fi
echo "버전: $(git -C "$APP_DIR" log -1 --format='%h %s')"
[ -f "$APP_DIR/deploy/install.sh" ] || die "저장소에 deploy/ 가 없습니다 — PC에서 커밋 · git push 한 뒤 다시 실행:  bash $0 $ARGS"
if ! cmp -s "$0" "$APP_DIR/deploy/install.sh"; then
  echo "저장소 안의 최신 설치 스크립트로 이어서 실행합니다."
  exec bash "$APP_DIR/deploy/install.sh" "$@"
fi

say "5/8 빌드"
cd "$APP_DIR/backend"
[ -x .venv/bin/python ] || python3.12 -m venv .venv
.venv/bin/pip install -q -r requirements-stt.txt
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent
. "$APP_DIR/deploy/engine.sh"   # AI 엔진(llama.cpp 서버) → /opt/ieumnote/llama (F16-d · F17)
ensure_engine "$APP_DIR"

say "6/8 설정(.env)"
ENV_FILE="$APP_DIR/backend/.env"
if [ ! -f "$ENV_FILE" ]; then
  [ -t 0 ] || die "$ENV_FILE 이 없습니다. 터미널에서 실행하세요(시연 비밀번호를 물어봅니다)."
  "$APP_DIR/backend/.venv/bin/python" - "$ENV_FILE" "$DATA_DIR" <<'PY'
import getpass, os, re, secrets, sys

env_file, data_dir = sys.argv[1], sys.argv[2]
print("시연 계정(seoyeon@school.kr · jihun@school.kr)의 비밀번호를 정하세요 — 시연을 볼 사람에게 알려 줄 값입니다.")
while True:
    pw = getpass.getpass("비밀번호 (8자 이상): ")
    if len(pw) < 8 or pw == "maum1234!":
        print("8자 이상이어야 하고, 개발용 기본값(maum1234!)은 안 됩니다.")
        continue
    if not re.fullmatch(r"[A-Za-z0-9!@%^*()\-_=+.,:;?]+", pw):
        print("쓸 수 있는 글자: 영문 · 숫자 · !@%^*()-_=+.,:;?   (공백 · 따옴표 · # · $ 는 안 됩니다)")
        continue
    if getpass.getpass("한 번 더: ") != pw:
        print("둘이 다릅니다.")
        continue
    break
text = f"""# 이음노트 시연 서버 설정 — deploy/install.sh 가 만들었다. 바꾼 뒤엔: systemctl restart ieumnote
# 항목 설명은 backend/.env.example
APP_ENV=demo
DATABASE_URL=sqlite:///{data_dir}/ieumnote.db
JWT_SECRET={secrets.token_urlsafe(48)}
# 학생 기록 칸 암호화 키(F5-1) — DB · 백업과 짝. 지우거나 바꾸면 이 DB · 백업을 열 수 없다. 값은 바로 아래 data_key.sh가 넣는다
# (암호화된 DB나 백업이 남아 있으면 새 키를 만들지 않고 멈춘다 — .env를 지우고 다시 설치하는 길에서도)
DATA_KEY=
DEMO_PASSWORD={pw}
LOGIN_MAX_FAILURES=10
LOGIN_LOCK_MINUTES=15
FRONTEND_DIST=../frontend/dist
# 모델(F12 · F16-d): 음성 인식 · AI 모델은 서비스가 쓸 수 있는 폴더에(ieumnote.service의 ReadWritePaths). 고른 모델은 그 폴더의 selected.json
STT_MODEL=small
STT_MODEL_DIR={data_dir}/models
LLM_ENGINE_PORT=11435
"""
fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
with os.fdopen(fd, "w") as f:
    f.write(text)
print(f"{env_file} 저장")
PY
fi
. "$APP_DIR/deploy/data_key.sh"   # 이미 있던 .env(다시 설치)에 키가 없으면 — 아직 평문 DB일 때만 새로 만든다
ensure_data_key "$ENV_FILE" "$DATA_DIR/ieumnote.db" "$APP_DIR/backend/.venv/bin/python"
chown "root:$SVC_USER" "$ENV_FILE" # 서비스는 읽기만, 고치는 건 root
chmod 640 "$ENV_FILE"

say "7/8 DB · 가상 데이터"
cd "$APP_DIR/backend"
run_as_svc() { runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 "$@"; }
if [ -s "$DATA_DIR/ieumnote.db" ]; then   # 다시 설치할 때: 이행 전 백업(F5-2, update.sh와 같다) — 서비스를 끄기 전에, 실패하면 서비스는 켜진 채로 멈춘다(화면 빌드는 이미 새것)
  run_as_svc .venv/bin/python -m app.backup \
    || die "이행 전 백업을 만들지 못해 멈췄습니다 — 서비스는 아직 켜져 있습니다(화면은 방금 새로 빌드됨). 위 줄의 까닭대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/install.sh $ARGS"
fi
systemctl stop ieumnote 2>/dev/null || true   # 다시 설치할 때: 이행하는 동안 옛 코드가 DB에 쓰지 않게(update.sh와 같다) — 새 서버엔 서비스가 없어 그냥 지나간다. 8/8에서 다시 켠다
run_as_svc .venv/bin/alembic upgrade head \
  || die "DB 구조에서 멈췄습니다 — 서비스는 꺼진 채입니다(사이트가 열리지 않음). 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/install.sh $ARGS"
if [ ! -f "$DATA_DIR/seeded-at" ]; then
  run_as_svc .venv/bin/python -m app.seed
  date >"$DATA_DIR/seeded-at"
else
  echo "가상 데이터는 $(cat "$DATA_DIR/seeded-at") 에 넣었음 — 다시 넣으려면 README의 '시연 데이터 초기화'"
fi
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR/models"
if [ ! -f "$DATA_DIR/models/selected.json" ]; then   # 처음 한 번: 음성 인식 small(0.5GB) · AI 경량(1.1GB)을 받아 고른다 — 못 받으면 나중에(학교 설정 또는 app.model_cli)
  run_as_svc .venv/bin/python -m app.model_cli stt small --select || echo "음성 인식 모델은 나중에: README 5절"
  run_as_svc .venv/bin/python -m app.model_cli llm light --select || echo "AI 모델은 나중에: README 5절"
fi

say "8/8 서비스 · HTTPS"
install -m 0644 "$APP_DIR/deploy/ieumnote.service" /etc/systemd/system/ieumnote.service
systemctl daemon-reload
systemctl enable -q ieumnote
systemctl restart ieumnote
for _ in $(seq 1 40); do
  curl -fsS -o /dev/null http://127.0.0.1:8000/api/health 2>/dev/null && break
  sleep 0.5
done
health=$(curl -fsS http://127.0.0.1:8000/api/health) || die "서비스가 뜨지 않았습니다. 기록 보기:  journalctl -u ieumnote -n 50"
echo "서비스 정상: $health"

# 주소 설정은 틀에서 찍어 낸다(deploy/caddyfile.sh: Caddyfile에 도메인을 넣고, www를 줬으면 Caddyfile.www의 블록을 붙인다).
# 새 이름으로 만들어 검사한 뒤 바꿔 넣는다: 검사에서 멈춰도 지금 쓰는 설정 파일은 그대로 남는다
bash "$APP_DIR/deploy/caddyfile.sh" "$DOMAIN" "$WWW" >/etc/caddy/Caddyfile.new
chmod 0644 /etc/caddy/Caddyfile.new
# 검사는 caddy 계정으로 — root로 하면 접속 기록 파일이 root 소유로 생겨 서비스(caddy 계정)가 열지 못한다
runuser -u caddy -- caddy validate --config /etc/caddy/Caddyfile.new --adapter caddyfile >/dev/null
mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
systemctl enable -q caddy
systemctl reload-or-restart caddy

cat <<MSG

설치 끝.
  주소:    $([ -n "$DOMAIN" ] && echo "https://$DOMAIN${WWW:+ (www.$DOMAIN 으로 들어와도 이 주소로 넘어온다)}  (DNS가 맞아 있으면 인증서는 1분 안에 — 늦게 맞췄으면 systemctl restart caddy, 안 되면 journalctl -u caddy -n 30)" || echo "http://<서버 공인 IP>  (도메인 없이 http — 시험용)")
  로그인:  seoyeon@school.kr 또는 jihun@school.kr / 방금 정한 비밀번호
  다음:    bash $APP_DIR/deploy/tailscale.sh  →  PC에서 Tailscale로 접속되는지 확인  →  bash $APP_DIR/deploy/firewall.sh
  기록:    journalctl -u ieumnote -f        인증서 · 접속: journalctl -u caddy -f
  갱신:    bash $APP_DIR/deploy/update.sh   (PC에서 push한 뒤)
MSG
