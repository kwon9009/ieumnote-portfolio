// 체험판 빌드인지(npm run build:trial). 서버의 TRIAL 설정은 backend/app/core/config.py에 있다
export const TRIAL = import.meta.env.VITE_TRIAL === "1"
