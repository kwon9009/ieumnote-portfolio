// 서버 시각("2026-10-22T09:02:13+09:00" — 한국 시간)을 화면 글자로. 결과 화면 · 검사 이력이 같이 쓴다
// 글자에서 바로 잘라 쓴다 — Date로 바꾸면 이 PC의 시간대가 끼어들 수 있어서

export function dateText(iso: string): string {
    return `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일` // "10월 22일"
}

export function timeText(iso: string): string {
    const hour = Number(iso.slice(11, 13))
    const minute = Number(iso.slice(14, 16))
    return `${hour < 12 ? "오전" : "오후"} ${hour % 12 === 0 ? 12 : hour % 12}시 ${minute}분` // "오전 9시 2분"
}
