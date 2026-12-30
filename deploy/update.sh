#!/usr/bin/env bash
# 저장소에 올린 새 코드를 서버에 반영한다. DB의 데이터는 그대로 둔다
#   bash /opt/ieumnote/deploy/update.sh
set -euo pipefail

APP_DIR=/opt/ieumnote
DATA_DIR=/var/lib/ieumnote
SVC_USER=ieumnote

say() { printf '\n\033[1;32m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "root로 실행하세요:  sudo bash $0"
[ -d "$APP_DIR/.git" ] || die "$APP_DIR 가 없습니다. install.sh를 먼저 실행하세요."

say "저장소"
self_before=$(sha256sum "$APP_DIR/deploy/update.sh" | cut -d" " -f1)
before=$(git -C "$APP_DIR" rev-parse --short HEAD)
git -C "$APP_DIR" pull -q --ff-only
after=$(git -C "$APP_DIR" rev-parse --short HEAD)
echo "${UPDATE_FROM:-$before}에서 $after: $(git -C "$APP_DIR" log -1 --format='%s')"
# 이 스크립트도 바뀌었으면 새 스크립트로 다시 시작한다
if [ -z "${UPDATE_FROM:-}" ] && [ "$(sha256sum "$APP_DIR/deploy/update.sh" | cut -d" " -f1)" != "$self_before" ]; then
  echo "새 update.sh로 이어서 실행합니다."
  UPDATE_FROM=$before exec bash "$APP_DIR/deploy/update.sh" "$@"
fi

say "파이썬 패키지"
cd "$APP_DIR/backend"
.venv/bin/pip install -q -r requirements-stt.txt

say "AI 엔진"
. "$APP_DIR/deploy/engine.sh"
ensure_engine "$APP_DIR"
ENV_FILE="$APP_DIR/backend/.env"
# 모델 설정이 없던 때 설치한 서버
if ! grep -q '^STT_MODEL_DIR=' "$ENV_FILE"; then
  printf '\nSTT_MODEL=small\nSTT_MODEL_DIR=%s/models\nLLM_ENGINE_PORT=11435\n' "$DATA_DIR" >>"$ENV_FILE"
  echo ".env에 STT_MODEL_DIR와 LLM_ENGINE_PORT 추가"
fi

say "암호화 키(DATA_KEY)"
. "$APP_DIR/deploy/data_key.sh"
ensure_data_key "$APP_DIR/backend/.env" "$DATA_DIR/ieumnote.db" "$APP_DIR/backend/.venv/bin/python"

say "설정 확인과 백업"
cd "$APP_DIR/backend"
# 새 코드가 .env를 읽을 수 있는지 본다. 화면은 아직 빌드하기 전이라 FRONTEND_DIST를 비운다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 FRONTEND_DIST= .venv/bin/python -c 'import app.main' \
  || die "설정(.env)을 읽지 못했습니다. 서비스는 이전 버전으로 켜져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/update.sh"
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.backup \
  || die "백업을 만들지 못해 멈췄습니다. 서비스는 이전 버전으로 켜져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/update.sh"

say "화면 빌드"
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent
cd "$APP_DIR/backend"
# 빌드한 화면을 읽을 수 있는지 서비스를 멈추기 전에 확인한다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c 'import app.main' \
  || die "빌드한 화면을 읽지 못했습니다. 서비스는 켜져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/update.sh"

say "마이그레이션"
cd "$APP_DIR/backend"
systemctl stop ieumnote # 마이그레이션 중에 이전 코드가 DB에 쓰지 않도록 멈춘다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/alembic upgrade head \
  || die "마이그레이션에 실패했습니다. 서비스는 꺼져 있습니다. 위 오류를 해결한 뒤 다시 실행하세요: bash $APP_DIR/deploy/update.sh"

say "모델"
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR/models"
if [ ! -f "$DATA_DIR/models/selected.json" ]; then
  runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.model_cli stt small --select || echo "음성 인식 모델을 받지 못했습니다. 나중에 받는 방법은 deploy/README.md에 있습니다."
  runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.model_cli llm light --select || echo "AI 모델을 받지 못했습니다. 나중에 받는 방법은 deploy/README.md에 있습니다."
fi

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
