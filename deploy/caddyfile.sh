#!/usr/bin/env bash
# Caddyfile의 __DOMAIN__을 도메인으로 바꿔 출력한다. 도메인이 없으면 :80을 쓴다
#   bash caddyfile.sh ieumnote.example.kr        도메인만
#   bash caddyfile.sh ieumnote.example.kr www    www 주소도 원 도메인으로 보낸다
set -euo pipefail

DOMAIN="${1:-}"
WWW="${2:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"

[ -z "$WWW" ] || [ "$WWW" = www ] || { echo "둘째 인자는 www만 됩니다(받은 값: $WWW)" >&2; exit 2; }
[ -z "$WWW" ] || [ -n "$DOMAIN" ] || { echo "www는 도메인과 함께 주어야 합니다" >&2; exit 2; }

fill() { sed "/^[[:space:]]*#/!s|__DOMAIN__|$1|g" "$2"; }

fill "${DOMAIN:-:80}" "$HERE/Caddyfile"
if [ "$WWW" = www ]; then
  echo
  fill "$DOMAIN" "$HERE/Caddyfile.www"
fi
