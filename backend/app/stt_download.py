"""축어록 음성 인식 모델 받기 (F12).

    backend 폴더에서:  .venv\\Scripts\\python.exe -m app.stt_download [모델 이름]

모델 이름을 비우면 .env의 STT_MODEL(기본 turbo). 허깅페이스 허브에서 STT_MODEL_DIR(기본 backend\\models) 아래 '이름' 폴더로 받는다 — 인터넷이 필요하다.
인터넷이 없는 교내망 PC는 다른 PC에서 받은 폴더를 USB로 같은 자리에 복사하면 된다(모델 파일에 학생 정보는 없다).
turbo(large-v3-turbo, 약 1.6GB — 한국어가 또렷, 40분 녹음에 16분쯤) · small(약 0.5GB — 가볍지만 오인식이 잦다, 7분쯤) · medium(약 1.5GB)."""
import sys

import os
from pathlib import Path

# 설정(core/config)은 들이지 않는다 — 비밀키(JWT_SECRET · DATA_KEY) 없이도 모델만 받을 수 있게(설치 install.ps1, F14-b). 값의 뜻은 config.py와 같다
STT_MODEL = os.getenv("STT_MODEL") or "turbo"
STT_MODEL_DIR = Path(os.getenv("STT_MODEL_DIR") or (Path(__file__).resolve().parents[1] / "models"))


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else STT_MODEL
    try:
        from faster_whisper import download_model
    except ImportError:
        print("faster-whisper 패키지가 없습니다. 먼저:  .venv\\Scripts\\python.exe -m pip install -r requirements-stt.txt")
        return 1
    target = STT_MODEL_DIR / name
    if (target / "model.bin").is_file():
        print(f"이미 있습니다: {target}")
        return 0
    print(f"{name} 모델을 받습니다 → {target}  (turbo 약 1.6GB, small 약 0.5GB. 인터넷 속도에 따라 몇 분)")
    download_model(name, output_dir=str(target))
    size = sum(item.stat().st_size for item in target.rglob("*") if item.is_file())
    print(f"받았습니다: {target} ({size / 2**20:.0f}MB). .env의 STT_MODEL={name} 이면 서버가 이 모델을 씁니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
