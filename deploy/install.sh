#!/usr/bin/env bash
# 이음노트 서버 설치. Ubuntu 22.04와 24.04에서 root로 실행한다. 다시 실행하면 끝난 단계는 건너뛴다
#
#   REPO=git@github.com:계정/저장소.git bash install.sh ieumnote.example.kr
#
#   첫째 인자  도메인. 비우면 http://서버IP로 연다(시험용)
#   둘째 인자  www를 주면 www 주소도 받는다. DNS에 www 레코드가 있어야 한다
#   REPO       받을 저장소. 처음 설치할 때만 필요하다
#
# 방화벽 설정(firewall.sh)은 접속이 끊길 수 있어 따로 실행한다
set -euo pipefail

DOMAIN="${1:-}"
WWW="${2:-}"
ARGS="$DOMAIN${WWW:+ $WWW}"
REPO="${REPO:-}"
APP_DIR=/opt/ieumnote
DATA_DIR=/var/lib/ieumnote
SVC_USER=ieumnote
KEY=/root/.ssh/ieumnote_deploy
NODE_MAJOR=24

say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

[ -z "$WWW" ] || [ "$WWW" = www ] || die "둘째 인자는 www만 됩니다(받은 값: $WWW). 예: bash $0 ieumnote.example.kr www"

[ "$(id -u)" -eq 0 ] || exec sudo REPO="$REPO" bash "$0" "$@"
[ -n "$REPO" ] || [ -d "$APP_DIR/.git" ] || die "저장소 주소가 없습니다. 예: REPO=git@github.com:계정/저장소.git bash $0 $ARGS"
# shellcheck source=/dev/null
. /etc/os-release
case "${VERSION_CODENAME:-}" in
  jammy | noble) ;;
  *) die "Ubuntu 22.04와 24.04용입니다: ${PRETTY_NAME:-?}" ;;
esac
export DEBIAN_FRONTEND=noninteractive

# 새 서버는 처음 몇 분 동안 자동 업데이트가 apt를 잠근다
wait_apt() {
  command -v cloud-init >/dev/null 2>&1 && timeout 600 cloud-init status --wait >/dev/null 2>&1 || true
  for i in $(seq 1 120); do
    fuser /var/lib/dpkg/lock-frontend /var/lib/apt/lists/lock >/dev/null 2>&1 || break
    [ "$i" -eq 1 ] && echo "자동 업데이트가 끝나기를 기다리는 중입니다(최대 10분)"
    sleep 5
  done
}

say "1/8 패키지"
wait_apt
apt-get update -qq
apt-get install -y -qq ca-certificates curl gnupg git ufw sqlite3 software-properties-common unattended-upgrades libgomp1 >/dev/null
timedatectl set-timezone Asia/Seoul || true

# 22.04의 기본 파이썬은 3.10이라 deadsnakes PPA에서 3.12를 받는다
if ! python3.12 -c 'import ensurepip' >/dev/null 2>&1; then
  if [ "$VERSION_CODENAME" = jammy ]; then
    add-apt-repository -y ppa:deadsnakes/ppa >/dev/null
    apt-get update -qq
  fi
  apt-get install -y -qq python3.12 python3.12-venv >/dev/null
fi

# 화면 빌드에 쓰는 Node. 설치 스크립트를 실행하는 대신 NodeSource의 키와 저장소 목록만 넣는다
if ! command -v node >/dev/null 2>&1 || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 22 ]; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --batch --yes --dearmor -o /etc/apt/keyrings/nodesource.gpg
  printf 'Types: deb\nURIs: https://deb.nodesource.com/node_%s.x/\nSuites: nodistro\nComponents: main\nSigned-By: /etc/apt/keyrings/nodesource.gpg\n' "$NODE_MAJOR" >/etc/apt/sources.list.d/nodesource.sources
  apt-get update -qq
  apt-get install -y -qq nodejs >/dev/null
fi

# https://caddyserver.com/docs/install
if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' >/etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy >/dev/null
fi
echo "python $(python3.12 --version | cut -d' ' -f2), node $(node --version), caddy $(caddy version | cut -d' ' -f1)"

say "2/8 서비스 계정과 폴더"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR" # ieumnote.service의 ReadWritePaths와 같은 폴더
install -d -m 0755 -o caddy -g caddy /var/log/caddy

say "3/8 GitHub 배포 키"
install -d -m 0700 /root/.ssh
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N "" -C "ieumnote-deploy@$(hostname)" -f "$KEY"
# 처음 접속할 때 묻지 않도록 GitHub의 서버 키를 미리 넣는다(docs.github.com의 GitHub's SSH key fingerprints)
grep -qs 'github.com ssh-ed25519' /root/.ssh/known_hosts || echo 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' >>/root/.ssh/known_hosts
grep -qs '^Host github.com' /root/.ssh/config || printf 'Host github.com\n  IdentityFile %s\n  IdentitiesOnly yes\n' "$KEY" >>/root/.ssh/config
chmod 600 /root/.ssh/config /root/.ssh/known_hosts
greeting=$(ssh -T -o BatchMode=yes git@github.com 2>&1 || true) # 인증에 성공해도 종료 코드가 1이다
case "$greeting" in
  *"successfully authenticated"*) echo "GitHub 접속 확인: ${greeting%%!*}" ;;
  *)
    cat <<MSG

아래 공개 키를 GitHub 저장소에 읽기 전용 배포 키로 등록한 뒤 이 스크립트를 다시 실행하세요.
  저장소의 Settings > Deploy keys > Add deploy key (Allow write access는 끈 채로)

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
[ -f "$APP_DIR/deploy/install.sh" ] || die "받은 저장소에 deploy 폴더가 없습니다. 저장소에 올린 뒤 다시 실행하세요: bash $0 $ARGS"
if ! cmp -s "$0" "$APP_DIR/deploy/install.sh"; then
  echo "저장소에 있는 최신 설치 스크립트로 이어서 실행합니다."
  exec bash "$APP_DIR/deploy/install.sh" "$@"
fi

say "5/8 빌드"
cd "$APP_DIR/backend"
[ -x .venv/bin/python ] || python3.12 -m venv .venv
.venv/bin/pip install -q -r requirements-stt.txt
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent
. "$APP_DIR/deploy/engine.sh"
ensure_engine "$APP_DIR"

say "6/8 설정(.env)"
ENV_FILE="$APP_DIR/backend/.env"
if [ ! -f "$ENV_FILE" ]; then
  [ -t 0 ] || die "$ENV_FILE 이 없습니다. 비밀번호를 물어보므로 터미널에서 실행하세요."
  "$APP_DIR/backend/.venv/bin/python" - "$ENV_FILE" "$DATA_DIR" <<'PY'
import getpass, os, re, secrets, sys

env_file, data_dir = sys.argv[1], sys.argv[2]
print("시연 계정(seoyeon@school.kr, jihun@school.kr)의 비밀번호를 정하세요. 시연을 볼 사람에게 알려 줄 값입니다.")
while True:
    pw = getpass.getpass("비밀번호 (8자 이상): ")
    if len(pw) < 8 or pw == "maum1234!":
        print("8자 이상이어야 하고, 개발용 기본값(maum1234!)은 안 됩니다.")
        continue
    if not re.fullmatch(r"[A-Za-z0-9!@%^*()\-_=+.,:;?]+", pw):
        print("영문, 숫자, !@%^*()-_=+.,:;? 만 쓸 수 있습니다.")
        continue
    if getpass.getpass("한 번 더: ") != pw:
        print("둘이 다릅니다.")
        continue
    break
text = f"""# deploy/install.sh가 만든 설정. 항목의 뜻은 backend/.env.example에 있다. 바꾼 뒤에는 systemctl restart ieumnote
APP_ENV=demo
DATABASE_URL=sqlite:///{data_dir}/ieumnote.db
JWT_SECRET={secrets.token_urlsafe(48)}
# 학생 기록의 암호화 키. 바꾸거나 잃으면 이 DB와 백업을 열 수 없다
DATA_KEY=
DEMO_PASSWORD={pw}
LOGIN_MAX_FAILURES=10
LOGIN_LOCK_MINUTES=15
FRONTEND_DIST=../frontend/dist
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
. "$APP_DIR/deploy/data_key.sh"
ensure_data_key "$ENV_FILE" "$DATA_DIR/ieumnote.db" "$APP_DIR/backend/.venv/bin/python"
chown "root:$SVC_USER" "$ENV_FILE" # 서비스 계정은 읽기만 한다
chmod 640 "$ENV_FILE"

say "7/8 DB와 가상 데이터"
cd "$APP_DIR/backend"
run_as_svc() { runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 "$@"; }
# 다시 설치하는 경우 마이그레이션 전에 백업한다
if [ -s "$DATA_DIR/ieumnote.db" ]; then
  run_as_svc .venv/bin/python -m app.backup \
    || die "백업을 만들지 못해 멈췄습니다. 서비스는 켜져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/install.sh $ARGS"
fi
systemctl stop ieumnote 2>/dev/null || true # 마이그레이션 중에 이전 코드가 DB에 쓰지 않도록 멈춘다
run_as_svc .venv/bin/alembic upgrade head \
  || die "마이그레이션에 실패했습니다. 서비스는 꺼져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/install.sh $ARGS"
if [ ! -f "$DATA_DIR/seeded-at" ]; then
  run_as_svc .venv/bin/python -m app.seed
  date >"$DATA_DIR/seeded-at"
else
  echo "가상 데이터는 이미 넣었습니다($(cat "$DATA_DIR/seeded-at")). 다시 넣는 방법은 deploy/README.md에 있습니다."
fi
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR/models"
# 음성 인식 0.5GB, AI 1.1GB. 받지 못해도 설치는 계속한다
if [ ! -f "$DATA_DIR/models/selected.json" ]; then
  run_as_svc .venv/bin/python -m app.model_cli stt small --select || echo "음성 인식 모델을 받지 못했습니다. 나중에 받는 방법은 deploy/README.md에 있습니다."
  run_as_svc .venv/bin/python -m app.model_cli llm light --select || echo "AI 모델을 받지 못했습니다. 나중에 받는 방법은 deploy/README.md에 있습니다."
fi

say "8/8 서비스와 HTTPS"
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

# 새 이름으로 만들어 검사한 뒤 바꿔 넣는다. 검사에 실패해도 지금 설정은 그대로 남는다
bash "$APP_DIR/deploy/caddyfile.sh" "$DOMAIN" "$WWW" >/etc/caddy/Caddyfile.new
chmod 0644 /etc/caddy/Caddyfile.new
# root로 검사하면 접속 기록 파일이 root 소유로 생겨 caddy가 열지 못한다
runuser -u caddy -- caddy validate --config /etc/caddy/Caddyfile.new --adapter caddyfile >/dev/null
mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
systemctl enable -q caddy
systemctl reload-or-restart caddy

cat <<MSG

설치 끝.
  주소:    $([ -n "$DOMAIN" ] && echo "https://$DOMAIN${WWW:+ (www.$DOMAIN 포함)}  인증서가 나올 때까지 1분쯤 걸립니다" || echo "http://<서버 공인 IP>")
  로그인:  seoyeon@school.kr 또는 jihun@school.kr / 방금 정한 비밀번호
  다음:    bash $APP_DIR/deploy/tailscale.sh 로 접속을 확인한 뒤 bash $APP_DIR/deploy/firewall.sh
  기록:    journalctl -u ieumnote -f, journalctl -u caddy -f
  갱신:    bash $APP_DIR/deploy/update.sh
MSG
