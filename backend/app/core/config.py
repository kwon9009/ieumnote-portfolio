# config.py
import os   # 환경변수를 읽는 도구
from dotenv import load_dotenv  # .env 파일을 읽어서 환경변수로 올려 줌

load_dotenv()   # 부르면 config.py가 있는 곳부터 위로 올라가며 .env를 찾음 -> backend/.env를 찾아냄

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ieumnote.db")  # 두 번째 칸이 없을 때 쓸 기본값 - 주소 그대로
JWT_SECRET = os.getenv("JWT_SECRET")  # 기본값으로 두면 그게 곧 git에 올라간 비밀키가 됨

if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET 환경변수가 설정되지 않았습니다. .env를 확인하거나 .env.example을 참고하여 JWT_SECRET를 설정하세요.")
