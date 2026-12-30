"""축어록 음성 인식 모델을 내려받는다.

    python -m app.stt_download [모델 이름]

모델 이름을 비우면 STT_MODEL(기본 turbo)을 받는다. 인터넷이 없는 PC에는 받은 폴더를 복사하면 된다.

- turbo: 약 1.6GB. 40분 녹음을 변환하는 데 16분쯤 걸린다.
- small: 약 0.5GB. 7분쯤 걸리지만 잘못 알아듣는 일이 잦다.
- medium: 약 1.5GB.
"""

import os
import sys
from pathlib import Path

# 비밀키(JWT_SECRET, DATA_KEY)가 없어도 받을 수 있도록 core/config를 쓰지 않는다
STT_MODEL = os.getenv("STT_MODEL") or "turbo"
STT_MODEL_DIR = Path(os.getenv("STT_MODEL_DIR") or (Path(__file__).resolve().parents[1] / "models"))


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else STT_MODEL
    try:
        from faster_whisper import download_model
    except ImportError:
        print(
            "faster-whisper 패키지가 없습니다. 먼저:  .venv\\Scripts\\python.exe -m pip install -r requirements-stt.txt"
        )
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
