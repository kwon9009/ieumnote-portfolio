#!/usr/bin/env bash
# 새 코드 반영 — PC에서 push한 뒤 서버에서:  bash /opt/ieumnote/deploy/update.sh
# 저장소 받기 → 파이썬 패키지 → 화면 빌드 → DB 구조(alembic) → 서비스 재시작 → 확인. 가상 데이터는 그대로 둔다.
set -euo pipefail

APP_DIR=/opt/ieumnote
DATA_DIR=/var/lib/ieumnote
SVC_USER=ieumnote

say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "root로 실행하세요:  sudo bash $0"
[ -d "$APP_DIR/.git" ] || die "$APP_DIR 가 없습니다 — install.sh 먼저"

say "저장소"
before=$(git -C "$APP_DIR" rev-parse --short HEAD)
git -C "$APP_DIR" pull -q --ff-only
after=$(git -C "$APP_DIR" rev-parse --short HEAD)
echo "$before → $after: $(git -C "$APP_DIR" log -1 --format='%s')"

say "빌드"
cd "$APP_DIR/backend"
.venv/bin/pip install -q -r requirements.txt
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent

say "DB 구조"
cd "$APP_DIR/backend"
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/alembic upgrade head

say "서비스"
if ! cmp -s "$APP_DIR/deploy/ieumnote.service" /etc/systemd/system/ieumnote.service; then
  install -m 0644 "$APP_DIR/deploy/ieumnote.service" /etc/systemd/system/ieumnote.service
  systemctl daemon-reload
fi
systemctl restart ieumnote
for _ in $(seq 1 40); do
  curl -fsS -o /dev/null http://127.0.0.1:8000/api/health 2>/dev/null && break
  sleep 0.5
done
health=$(curl -fsS http://127.0.0.1:8000/api/health) || die "서비스가 뜨지 않았습니다. 기록 보기:  journalctl -u ieumnote -n 50"
echo "서비스 정상: $health"
