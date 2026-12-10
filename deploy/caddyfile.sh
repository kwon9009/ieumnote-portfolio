#!/usr/bin/env bash
# Caddy 설정을 찍어 낸다(표준 출력으로). install.sh가 불러 /etc/caddy/Caddyfile을 만든다. 서버의 설정 파일을 틀에서 다시 만들 때도 쓴다(README 5절 '도메인').
#
#   bash caddyfile.sh ieumnote.example.kr www    도메인과, www 주소를 원 도메인으로 넘기는 블록
#   bash caddyfile.sh ieumnote.example.kr        도메인만
#   bash caddyfile.sh                            도메인 없이 :80 (시험용)
#
# 틀은 같은 폴더의 Caddyfile(사이트)과 Caddyfile.www(www 넘기기)다. 주석이 아닌 줄의 __DOMAIN__ 만 바꾼다.
set -euo pipefail

DOMAIN="${1:-}"
WWW="${2:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"

[ -z "$WWW" ] || [ "$WWW" = www ] || { echo "둘째 인자는 www만 됩니다(받은 값: $WWW)" >&2; exit 2; }
[ -z "$WWW" ] || [ -n "$DOMAIN" ] || { echo "www는 도메인과 함께 줍니다" >&2; exit 2; }

fill() { sed "/^[[:space:]]*#/!s|__DOMAIN__|$1|g" "$2"; }

fill "${DOMAIN:-:80}" "$HERE/Caddyfile"
if [ "$WWW" = www ]; then
  echo
  fill "$DOMAIN" "$HERE/Caddyfile.www"
fi
