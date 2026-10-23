#!/usr/bin/env bash
# 공개 포트를 80 · 443만 남긴다(+ Tailscale용 41641/udp). SSH(22)는 Tailscale 안에서만.
# 안전장치: 지금 이 접속이 Tailscale을 거친 것이 아니면 멈춘다 — 22를 닫는 순간 끊기기 때문.
#   PC에서  ssh root@ieumnote  로 들어온 창에서 실행한다. 계정이 ubuntu여도 Tailscale에서는 root@ 로 들어온다(서버 비밀번호 · 키와 무관).
set -euo pipefail

die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

# root가 아니면 SSH 접속 정보를 지킨 채 스스로 sudo — 그냥 sudo는 SSH_CONNECTION을 지워 아래 검사를 못 한다
[ "$(id -u)" -eq 0 ] || exec sudo --preserve-env=SSH_CONNECTION bash "$0" "$@"
command -v tailscale >/dev/null 2>&1 || die "tailscale.sh 먼저"
state=$(tailscale status --json 2>/dev/null | python3 -c 'import json, sys; print(json.load(sys.stdin)["BackendState"])' 2>/dev/null || true)
[ "$state" = "Running" ] || die "Tailscale이 켜져 있지 않습니다(상태: ${state:-없음}). tailscale.sh 먼저"

client="${SSH_CONNECTION:-}" # 없으면(콘솔 · sudo가 지움) 빈 값 — set -u에서 죽지 않게
client="${client%% *}"       # 이 SSH 접속의 상대 IP. Tailscale 주소는 100.64.0.0/10 (100.64.x.x ~ 100.127.x.x) 또는 fd7a:115c:a1e0::/48
case "$client" in
  100.6[4-9].* | 100.[7-9][0-9].* | 100.1[01][0-9].* | 100.12[0-7].* | fd7a:115c:a1e0:*)
    echo "지금 접속은 Tailscale을 거쳤습니다($client) — 22를 닫아도 끊기지 않습니다." ;;
  "")
    die "SSH 접속 정보가 없습니다(콘솔이거나 sudo가 지웠습니다). PC에서  ssh root@ieumnote  로 들어온 창에서 sudo 없이 실행하세요." ;;
  *)
    die "지금 접속($client)이 Tailscale을 거친 것이 아닙니다. PC에서  ssh root@ieumnote  로 다시 들어온 뒤 실행하세요 — 아니면 22가 닫히는 순간 끊깁니다." ;;
esac

ufw --force reset >/dev/null
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow in on tailscale0 comment 'Tailscale 안에서는 전부(SSH 포함)' >/dev/null
ufw allow 80/tcp comment 'HTTP - HTTPS로 넘김, 인증서 발급' >/dev/null
ufw allow 443/tcp comment 'HTTPS' >/dev/null
ufw allow 41641/udp comment 'Tailscale 직접 연결' >/dev/null
ufw --force enable >/dev/null
ufw status verbose
echo
echo "끝. 인터넷에 열린 포트는 80 · 443(+ Tailscale용 41641/udp)뿐입니다. 서버 업체 콘솔에 방화벽 설정이 따로 있으면 거기서는 이제 22를 닫습니다(80 · 443은 그대로)."
