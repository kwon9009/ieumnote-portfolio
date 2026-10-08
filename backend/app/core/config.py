# config.py : 환경변수 읽기, DB 연결 주소, JWT 비밀키, 로그인 유지 시간 등 설정값을 모아 둔 곳

import os   # 환경변수를 읽는 도구
from dotenv import load_dotenv  # .env 파일을 읽어서 환경변수로 올려 줌

load_dotenv()   # 부르면 config.py가 있는 곳부터 위로 올라가며 .env를 찾음 -> backend/.env를 찾아냄

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ieumnote.db")  # 두 번째 칸이 없을 때 쓸 기본값 - 주소 그대로
JWT_SECRET = os.getenv("JWT_SECRET")  # 기본값으로 두면 그게 곧 git에 올라간 비밀키가 됨

if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET 환경변수가 설정되지 않았습니다. .env를 확인하거나 .env.example을 참고하여 JWT_SECRET를 설정하세요.")

if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET이 너무 짧습니다(32자 이상). .env.example에 적힌 명령으로 새로 만드세요.")

# 로그인 유지 시간(분). 상담실 PC는 여럿이 쓸 수 있어서 하루 근무 시간 정도로 짧게 설정
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv('ACCESS_TOKEN_EXPIRE_MINUTES', 480))    # os.getenv는 문자열을 반환하므로 int로 변환. 기본값은 480분(8시간)
