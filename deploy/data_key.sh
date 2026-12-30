# install.sh와 update.sh가 source로 불러 쓴다
# ensure_data_key <.env 파일> <DB 파일> <파이썬>: DATA_KEY가 없으면 새로 만든다
# 이미 암호화된 DB나 백업이 있으면 새 키로 열 수 없으므로 만들지 않고 멈춘다
ensure_data_key() {
  local env_file=$1 db_file=$2 python=$3 key
  [ -f "$env_file" ] || die "$env_file 이 없습니다. install.sh를 다시 실행해 만드세요."
  if grep -q '^DATA_KEY=.' "$env_file"; then
    echo "DATA_KEY 있음"
    return 0
  fi
  # 암호화한 값은 'enc:v1:'로 시작한다
  if [ -f "$db_file" ] && sqlite3 "$db_file" "SELECT 1 FROM students WHERE concern_group LIKE 'enc:v1:%' UNION ALL SELECT 1 FROM cases WHERE risk_level LIKE 'enc:v1:%' LIMIT 1" 2>/dev/null | grep -q 1; then
    die "$env_file 에 DATA_KEY가 없는데 DB는 이미 암호화되어 있습니다. 이전 .env의 DATA_KEY를 넣고 다시 실행하세요. 키를 잃었으면 deploy/README.md를 보세요."
  fi
  # 백업도 그때의 키로만 열린다
  if compgen -G "$(dirname "$db_file")/backups/*.inbak" >/dev/null; then
    die "$env_file 에 DATA_KEY가 없는데 백업 파일이 있습니다. 이전 .env의 DATA_KEY를 넣고 다시 실행하세요. 키를 잃었으면 deploy/README.md를 보세요."
  fi
  key=$("$python" -c "import secrets; print(secrets.token_urlsafe(32))")
  if grep -q '^DATA_KEY=$' "$env_file"; then
    sed -i "s/^DATA_KEY=\$/DATA_KEY=$key/" "$env_file"
  else
    printf '\nDATA_KEY=%s\n' "$key" >>"$env_file"
  fi
  echo "DATA_KEY를 새로 만들어 $env_file 에 넣었습니다."
}
