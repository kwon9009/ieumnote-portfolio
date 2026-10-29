#!/usr/bin/env bash
# 새 코드 반영 — PC에서 push한 뒤 서버에서:  bash /opt/ieumnote/deploy/update.sh
# 저장소 받기 → 파이썬 패키지 → 화면 빌드 → 암호화 키 → 서비스 멈춤 · DB 구조(alembic) → 서비스 재시작 → 확인. 가상 데이터는 그대로 둔다.
set -euo pipefail

APP_DIR=/opt/ieumnote
DATA_DIR=/var/lib/ieumnote
SVC_USER=ieumnote

say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "root로 실행하세요:  sudo bash $0"
[ -d "$APP_DIR/.git" ] || die "$APP_DIR 가 없습니다 — install.sh 먼저"

say "저장소"
self_before=$(sha256sum "$APP_DIR/deploy/update.sh" | cut -d" " -f1)
before=$(git -C "$APP_DIR" rev-parse --short HEAD)
git -C "$APP_DIR" pull -q --ff-only
after=$(git -C "$APP_DIR" rev-parse --short HEAD)
echo "${UPDATE_FROM:-$before} → $after: $(git -C "$APP_DIR" log -1 --format='%s')"
# 이 스크립트 자신이 바뀌었으면 새 판으로 처음부터 다시 — 새로 생긴 단계(예: 암호화 키)를 이번 갱신에서 바로 밟게 (install.sh와 같은 방식)
if [ -z "${UPDATE_FROM:-}" ] && [ "$(sha256sum "$APP_DIR/deploy/update.sh" | cut -d" " -f1)" != "$self_before" ]; then
  echo "새 update.sh로 이어서 실행합니다."
  UPDATE_FROM=$before exec bash "$APP_DIR/deploy/update.sh" "$@"
fi

say "빌드"
cd "$APP_DIR/backend"
.venv/bin/pip install -q -r requirements.txt
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent

say "암호화 키(DATA_KEY)"
. "$APP_DIR/deploy/data_key.sh"
ensure_data_key "$APP_DIR/backend/.env" "$DATA_DIR/ieumnote.db" "$APP_DIR/backend/.venv/bin/python"

say "DB 구조"
cd "$APP_DIR/backend"
# 서비스를 끄기 전에 새 코드가 설정(.env)을 읽을 수 있는지 미리 본다 — .env 실수는 사이트가 켜진 채로 잡힌다(설정 · 빌드 폴더만 보고 DB에는 붙지 않는다)
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c 'import app.main' \
  || die "설정(.env) 오류 — 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh  (서비스는 옛 판 그대로 돌고 있습니다)"
systemctl stop ieumnote   # 이행하는 동안 옛 코드가 DB에 쓰지 않게 — 아래 '서비스'에서 다시 켠다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/alembic upgrade head \
  || die "DB 구조에서 멈췄습니다 — 서비스는 꺼진 채입니다(사이트가 열리지 않음). 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh"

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
