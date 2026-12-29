#!/usr/bin/env bash
# 새 코드 반영 — PC에서 push한 뒤 서버에서:  bash /opt/ieumnote/deploy/update.sh
# 저장소 받기 → 파이썬 패키지 → 암호화 키 → 설정 확인 · 이행 전 백업 → 화면 빌드 → 서비스 멈춤 · DB 구조(alembic) → 서비스 재시작 → 확인. 가상 데이터는 그대로 둔다.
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

say "파이썬 패키지"
cd "$APP_DIR/backend"
.venv/bin/pip install -q -r requirements-stt.txt

say "AI 엔진"
. "$APP_DIR/deploy/engine.sh"
ensure_engine "$APP_DIR"
ENV_FILE="$APP_DIR/backend/.env"
if ! grep -q '^STT_MODEL_DIR=' "$ENV_FILE"; then   # F17 전에 설치한 서버: 모델 폴더 · 엔진 포트 줄을 더한다
  printf '\n# 모델(F12 · F16-d) — update.sh가 더함\nSTT_MODEL=small\nSTT_MODEL_DIR=%s/models\nLLM_ENGINE_PORT=11435\n' "$DATA_DIR" >>"$ENV_FILE"
  echo ".env에 STT_MODEL_DIR · LLM_ENGINE_PORT 추가"
fi

say "암호화 키(DATA_KEY)"
. "$APP_DIR/deploy/data_key.sh"
ensure_data_key "$APP_DIR/backend/.env" "$DATA_DIR/ieumnote.db" "$APP_DIR/backend/.venv/bin/python"

say "설정 확인 · 이행 전 백업"
cd "$APP_DIR/backend"
# 화면을 빌드하기 전에, 서비스를 끄기 전에 — 여기서 멈추면 화면 · API 모두 옛 판 그대로 돈다
# 새 코드가 설정(.env)을 읽을 수 있는지 미리 본다(DB에는 붙지 않는다). 화면 빌드 폴더는 아직 옛것이라 여기선 보지 않는다(FRONTEND_DIST=) —
# 지난 빌드가 망가졌어도 이 명령을 다시 돌리면 아래 '화면 빌드'가 고친다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 FRONTEND_DIST= .venv/bin/python -c 'import app.main' \
  || die "설정(.env) 오류 — 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh  (서비스는 옛 판 그대로 돌고 있습니다)"
# 이행 전 백업(F5-2) — 온라인 백업이라 켜진 채로 일관된 사본이 뜬다. 명령으로 만든 백업이라 개수로 솎지 않고 14일 남는다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.backup \
  || die "이행 전 백업을 만들지 못해 멈췄습니다 — 서비스는 옛 판 그대로 돌고 있습니다. 위 줄의 까닭대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh"

say "화면 빌드"
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund --loglevel=error
npm run build --silent
cd "$APP_DIR/backend"
# 새 화면 빌드까지 읽히는지 — 서비스를 끄기 전에 한 번 더(망가진 빌드로 서비스를 다시 켜지 않게)
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c 'import app.main' \
  || die "화면 빌드 결과를 읽지 못했습니다 — 서비스는 아직 켜져 있습니다(API는 옛 판). 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh"

say "DB 구조"
cd "$APP_DIR/backend"
systemctl stop ieumnote   # 이행하는 동안 옛 코드가 DB에 쓰지 않게 — 아래 '서비스'에서 다시 켠다
runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/alembic upgrade head \
  || die "DB 구조에서 멈췄습니다 — 서비스는 꺼진 채입니다(사이트가 열리지 않음). 위 오류의 마지막 줄대로 고친 뒤 같은 명령: bash $APP_DIR/deploy/update.sh"

say "모델"
install -d -m 0750 -o "$SVC_USER" -g "$SVC_USER" "$DATA_DIR/models"
if [ ! -f "$DATA_DIR/models/selected.json" ]; then   # 처음 한 번(F17): 음성 인식 small · AI 경량을 받아 고른다 — 못 받으면 서비스는 그대로 켜고 나중에
  runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.model_cli stt small --select || echo "음성 인식 모델은 나중에: README 5절"
  runuser -u "$SVC_USER" -- env HOME="$DATA_DIR" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.model_cli llm light --select || echo "AI 모델은 나중에: README 5절"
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
