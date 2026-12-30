#!/usr/bin/env bash
# 80, 443, 41641/udp(Tailscale)만 열고 SSH는 Tailscale 안에서만 받는다
# Tailscale로 들어온 접속(ssh root@ieumnote)에서 실행해야 한다. 아니면 22번 포트를 닫는 순간 끊기므로 멈춘다
set -euo pipefail

die() { printf '\n\033[1;31m!! %s\033[0m\n' "$*" >&2; exit 1; }

# sudo가 SSH_CONNECTION을 지우면 아래 검사를 할 수 없다
[ "$(id -u)" -eq 0 ] || exec sudo --preserve-env=SSH_CONNECTION bash "$0" "$@"
command -v tailscale >/dev/null 2>&1 || die "tailscale.sh를 먼저 실행하세요."
state=$(tailscale status --json 2>/dev/null | python3 -c 'import json, sys; print(json.load(sys.stdin)["BackendState"])' 2>/dev/null || true)
[ "$state" = "Running" ] || die "Tailscale이 켜져 있지 않습니다(상태: ${state:-없음}). tailscale.sh를 먼저 실행하세요."

client="${SSH_CONNECTION:-}"
client="${client%% *}" # 접속한 쪽의 IP. Tailscale의 주소는 100.64.0.0/10이나 fd7a:115c:a1e0::/48이다
case "$client" in
  100.6[4-9].* | 100.[7-9][0-9].* | 100.1[01][0-9].* | 100.12[0-7].* | fd7a:115c:a1e0:*)
    echo "Tailscale로 들어온 접속입니다($client). 22번 포트를 닫아도 끊기지 않습니다." ;;
  "")
    die "SSH 접속 정보가 없습니다. ssh root@ieumnote 로 들어온 창에서 sudo 없이 실행하세요." ;;
  *)
    die "Tailscale로 들어온 접속이 아닙니다($client). ssh root@ieumnote 로 다시 들어온 뒤 실행하세요." ;;
esac

ufw --force reset >/dev/null
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow in on tailscale0 comment 'Tailscale (SSH)' >/dev/null
ufw allow 80/tcp comment 'HTTP' >/dev/null
ufw allow 443/tcp comment 'HTTPS' >/dev/null
ufw allow 41641/udp comment 'Tailscale' >/dev/null
ufw --force enable >/dev/null
ufw status verbose
echo
echo "방화벽을 켰습니다. 서버 업체의 콘솔에 방화벽 설정이 따로 있으면 그곳에서도 22번 포트를 닫으세요."
