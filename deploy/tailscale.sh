#!/usr/bin/env bash
# SSH를 인터넷에 열지 않고 Tailscale 안에서만 쓰기 위한 설치
# 로그인 주소가 나오면 PC의 브라우저에서 같은 계정으로 승인한다. 그 뒤로는 ssh root@ieumnote 로 접속한다
set -euo pipefail

[ "$(id -u)" -eq 0 ] || exec sudo bash "$0" "$@"
# shellcheck source=/dev/null
. /etc/os-release
case "${VERSION_CODENAME:-}" in
  jammy | noble) ;;
  *) echo "Ubuntu 22.04와 24.04용입니다: ${PRETTY_NAME:-?}" >&2; exit 1 ;;
esac

if ! command -v tailscale >/dev/null 2>&1; then
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/${VERSION_CODENAME}.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq tailscale >/dev/null
fi

tailscale up --ssh --hostname ieumnote

echo
# 같은 이름의 서버가 Tailscale에 남아 있으면 이름 뒤에 -1이 붙는다
name=$(tailscale status --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].split(".")[0])')
ip4=$(tailscale ip -4)
echo "Tailscale 이름: $name, 주소: $ip4"
if [ "$name" != ieumnote ]; then
  echo "  이름이 ieumnote가 아닙니다. login.tailscale.com의 Machines에서 이전 서버를 지운 뒤 실행하세요: tailscale set --hostname ieumnote"
fi
echo
echo "PC에서 접속을 확인하세요: ssh root@$name (이름으로 안 되면 ssh root@$ip4)"
echo "윈도우에서 권한 오류가 나면: ssh root+password@$name (비밀번호는 아무 값이나)"
echo "접속한 창에서 이어서 실행하세요: bash /opt/ieumnote/deploy/firewall.sh"
