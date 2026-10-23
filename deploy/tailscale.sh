#!/usr/bin/env bash
# Tailscale 설치 + 켜기 — 관리 접속(SSH)은 공인 인터넷이 아니라 Tailscale 안에서만 하려고.
# 끝에 로그인 주소가 뜬다 → PC 브라우저에서 열어 Tailscale 계정(PC와 같은 계정)으로 승인.
# 그 뒤 PC에서:  ssh root@ieumnote   (Tailscale SSH — 비밀번호 · 키 없이 Tailscale 로그인으로 확인한다)
set -euo pipefail

[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@" # 계정이 ubuntu면 스스로 sudo
# shellcheck source=/dev/null
. /etc/os-release
case "${VERSION_CODENAME:-}" in
  jammy | noble) ;;
  *) echo "Ubuntu 22.04 · 24.04용입니다: ${PRETTY_NAME:-?}" >&2; exit 1 ;;
esac

if ! command -v tailscale >/dev/null 2>&1; then
  # 공식 apt 저장소(pkgs.tailscale.com/stable) — 설치 스크립트(curl | sh) 대신 키와 목록만 직접 넣는다
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq tailscale >/dev/null
fi

# --ssh: Tailscale SSH 서버 켜기 · --hostname: Tailscale 안에서 부를 이름(ssh root@ieumnote)
# 로그인이 안 돼 있으면 주소를 띄우고 승인될 때까지 기다린다
tailscale up --ssh --hostname ieumnote

echo
# 실제 이름 · 주소를 찍는다 — 옛 서버가 tailnet에 남아 있으면 이름이 ieumnote-1 이 된다
name=$(tailscale status --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].split(".")[0])')
ip4=$(tailscale ip -4)
echo "이 서버의 Tailscale 이름: $name    주소: $ip4   (둘 다 적어 두세요)"
if [ "$name" != ieumnote ]; then
  echo "  이름이 ieumnote가 아닙니다 — 옛 서버가 Tailscale에 남아 있으면 -1이 붙습니다. login.tailscale.com → Machines 에서 옛 것을 지운 뒤:  tailscale set --hostname ieumnote"
fi
echo
echo "PC(같은 Tailscale 계정으로 로그인된)에서 확인:  ssh root@$name      이름이 안 풀리면 주소로:  ssh root@$ip4"
echo "  윈도우 ssh가 '권한 없음'이라고 하면:  ssh root+password@$name  (비밀번호는 아무거나)"
echo "접속이 되면 그 창에서(sudo 없이):  bash /opt/ieumnote/deploy/firewall.sh"
