"""이음노트 API 진입점.

실행: backend 폴더에서  uvicorn app.main:app --reload
확인: http://127.0.0.1:8000/health  (서버 생존 확인)
      http://127.0.0.1:8000/docs    (FastAPI가 자동으로 만들어주는 API 문서)
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="이음노트 API", version="0.1.0")

# CORS: 나중에 붙일 React 개발 서버(다른 포트에서 돌아감)가
# 이 API를 호출할 수 있게 허용해 두는 것. 없으면 브라우저가 요청을 막는다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    """서버가 살아 있는지 확인하는 가장 단순한 엔드포인트."""
    return {"status": "ok", "service": "ieumnote"}
