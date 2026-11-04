import { useEffect, useSyncExternalStore } from "react"

import { getSettings } from "./api"
import type { SettingsOut } from "./types"

// 학교 설정 저장소 (F14-a, 결정 78): 서버의 학교 설정(학교 이름 · Wee 설치 구분 · 2학기 시작일 · 교시 시각)과 내 나이스 값을 한 번 받아 두고 여러 화면이 같이 본다 —
// 상담일지의 교시 버튼(LogForm) · 대장의 학기 기간(LedgerExport) · 확인서의 학교 이름(CertificateExport) · 나이스 파일의 값 줄(NeisExport).
// 설정 화면이 저장하면 그 응답으로 바로 바꿔 넣는다. 아직 안 받았거나 받지 못했으면 null — 화면은 기본값(아래 DEFAULT_*)으로 그린다
export const DEFAULT_PERIODS = ["09:00", "09:55", "10:50", "11:45", "13:30", "14:25", "15:20"]
export const DEFAULT_TERM = "09-01" // 2학기 시작일 'MM-DD'

let cache: SettingsOut | null = null
let loading: Promise<void> | null = null
const listeners = new Set<() => void>()

function emit() {
    for (const listener of listeners) listener()
}

// 서버에서 받는다 — 받는 중이면 그 약속을, 이미 있으면(force가 아니면) 바로. 401은 만료 창이, 서버 끊김은 맨 위 한 줄이 알리므로 여기선 조용히 기본값으로
export function loadSettings(force = false): Promise<void> {
    if (loading !== null) return loading
    if (cache !== null && !force) return Promise.resolve()
    loading = getSettings()
        .then((next) => { cache = next })
        .catch(() => undefined)
        .finally(() => { loading = null; emit() })
    return loading
}

export function setSettings(next: SettingsOut) {
    cache = next
    emit()
}

function subscribe(listener: () => void) {
    listeners.add(listener)
    return () => { listeners.delete(listener) }
}

function snapshot() {
    return cache
}

export function useSettings(): SettingsOut | null {
    const value = useSyncExternalStore(subscribe, snapshot, snapshot)
    useEffect(() => {
        if (value === null) loadSettings()
    }, [value])
    return value
}

export function periodsOf(settings: SettingsOut | null): string[] {
    return settings?.school.periods ?? DEFAULT_PERIODS
}

function iso(d: Date): string {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

// 학년도의 학기 기간 — 1학기는 3월 1일부터 2학기 시작일 전날까지, 2학기는 그날부터 다음 해 2월 말일까지(초·중등교육법 시행령 제44조 — 2학기 시작일은 학교 설정)
export function termRange(year: number, term: "first" | "second", secondFrom: string): { start: string; end: string } {
    const [month, day] = secondFrom.split("-").map(Number)
    if (term === "second") return { start: iso(new Date(year, month - 1, day)), end: iso(new Date(year + 1, 2, 0)) }
    return { start: `${year}-03-01`, end: iso(new Date(year, month - 1, day - 1)) }
}
