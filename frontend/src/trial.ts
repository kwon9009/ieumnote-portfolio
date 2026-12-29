// 체험판으로 빌드했는가: npm run build:trial이 .env.trial의 VITE_TRIAL을 넣는다. 서버 쪽 스위치는 backend/app/core/config.py의 TRIAL이다.
// 체험판은 포트폴리오를 보는 누구나 비밀번호 없이 들어와 눌러 보는 판이다. 서버가 한동안 조용하면 꺼지고, 다시 켜질 때 가상 자료로 새로 채운다(backend/vercel_app.py).
// 빌드할 때 정해지는 값이라 화면이 서버의 답을 기다리지 않고 바로 체험판의 첫 화면을 그린다
export const TRIAL = import.meta.env.VITE_TRIAL === "1"
