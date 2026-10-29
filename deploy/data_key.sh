# 칸 암호화 키(DATA_KEY, F5-1) — install.sh · update.sh가 함께 쓴다(source). say · die는 부르는 스크립트의 것.
# .env에 키가 없으면 '아직 암호화된 값이 없는 DB'일 때만 새로 만든다. 이미 암호화된 DB인데 키 줄이 없으면 새로 만들지 않고 멈춘다 —
# 새 키로는 그 DB를 열 수 없고, 그러면 원인(줄을 지움)이 '키가 다름' 뒤로 숨기 때문이다.
# 쓰는 법:  ensure_data_key <.env 파일> <DB 파일> <파이썬>
ensure_data_key() {
  local env_file=$1 db_file=$2 python=$3 key
  [ -f "$env_file" ] || die "$env_file 이 없습니다 — install.sh를 다시 돌려 만드세요(키만 든 .env를 따로 만들지 않습니다)"
  if grep -q '^DATA_KEY=.' "$env_file"; then
    echo "DATA_KEY 있음"
    return 0
  fi
  # 암호화된 값이 있는가 — 학생마다 관심군 칸, 케이스마다 위험도 칸이 'enc:v1:'로 시작한다(F5-1b부터). 표가 아직 없으면(새 설치) 빈 답
  if [ -f "$db_file" ] && sqlite3 "$db_file" "SELECT 1 FROM students WHERE concern_group LIKE 'enc:v1:%' UNION ALL SELECT 1 FROM cases WHERE risk_level LIKE 'enc:v1:%' LIMIT 1" 2>/dev/null | grep -q 1; then
    die "DATA_KEY가 $env_file 에 없습니다 — 이 DB는 이미 그 키로 암호화돼 있어 새 키로는 열 수 없습니다. 예전 .env의 DATA_KEY 값을 되돌려 넣고 다시 실행하세요. 되돌릴 수 없으면 deploy/README.md 5절 '키를 잃었을 때'."
  fi
  key=$("$python" -c "import secrets; print(secrets.token_urlsafe(32))")
  if grep -q '^DATA_KEY=$' "$env_file"; then
    sed -i "s/^DATA_KEY=\$/DATA_KEY=$key/" "$env_file"   # 값이 빈 줄이 있으면 그 자리에
  else
    printf '\nDATA_KEY=%s\n' "$key" >>"$env_file"         # 앞에 줄바꿈 — .env 끝에 줄바꿈이 없어도 앞 줄과 붙지 않게
  fi
  echo "DATA_KEY를 새로 만들어 $env_file 에 넣었습니다(값은 화면에 찍지 않음)"
}
