# install.sh와 update.sh가 source로 불러 쓴다
# ensure_engine <앱 폴더>: llama.cpp 서버를 받아 SHA-256을 확인하고 <앱 폴더>/llama에 둔다
LLAMA_TAG=b12142
LLAMA_SHA=14b8487cba9882c56327dcaba6a43f014bae9fa1aa69273d2654790ce7e95af4
ensure_engine() {
  local app_dir=$1 dir="$1/llama" tgz="/root/llama-$LLAMA_TAG-bin-ubuntu-x64.tar.gz" found
  dpkg -s libgomp1 >/dev/null 2>&1 || apt-get install -y -qq libgomp1 >/dev/null # llama-server가 쓰는 OpenMP 런타임
  if [ -x "$dir/llama-server" ] && [ "$(cat "$dir/VERSION" 2>/dev/null)" = "$LLAMA_TAG" ]; then
    echo "AI 엔진 $LLAMA_TAG 있음"
    return 0
  fi
  [ -f "$tgz" ] || curl -fsSL -o "$tgz" "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/llama-$LLAMA_TAG-bin-ubuntu-x64.tar.gz"
  if ! echo "$LLAMA_SHA  $tgz" | sha256sum -c --quiet; then
    rm -f "$tgz"
    die "llama.cpp 압축 파일의 SHA-256이 다릅니다. 받은 파일을 지웠으니 다시 실행하세요."
  fi
  rm -rf "$dir.new"
  mkdir -p "$dir.new/src" "$dir.new/keep"
  tar -xzf "$tgz" -C "$dir.new/src"
  found=$(find "$dir.new/src" -type f -name llama-server | head -1)
  [ -n "$found" ] || die "압축 파일 안에 llama-server가 없습니다"
  cp "$found" "$dir.new/keep/"
  find "$(dirname "$found")" -maxdepth 1 -name '*.so*' -exec cp -P {} "$dir.new/keep/" \;
  rm -rf "$dir"
  mv "$dir.new/keep" "$dir"
  rm -rf "$dir.new"
  chmod 755 "$dir/llama-server"
  echo "$LLAMA_TAG" >"$dir/VERSION"
  echo "AI 엔진 $LLAMA_TAG 설치: $dir ($(ls "$dir" | wc -l)개 파일)"
}
