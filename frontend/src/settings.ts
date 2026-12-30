import { useEffect, useSyncExternalStore } from "react"

import { getSettings } from "./api"
import type { SettingsOut } from "./types"

// 학교 설정을 한 번만 받아 여러 화면이 함께 쓴다. 받기 전에는 기본값을 쓴다
export const DEFAULT_PERIODS = ["09:00", "09:55", "10:50", "11:45", "13:30", "14:25", "15:20"]
export const DEFAULT_TERM = "09-01" // MM-DD

let cache: SettingsOut | null = null
let loading: Promise<void> | null = null
const listeners = new Set<() => void>()

function emit() {
    for (const listener of listeners) listener()
}

// 이미 받았으면 그대로 쓰고, force면 다시 받는다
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

// 1학기는 3월 1일부터 2학기 시작일 전날까지, 2학기는 다음 해 2월 말일까지
export function termRange(year: number, term: "first" | "second", secondFrom: string): { start: string; end: string } {
    const [month, day] = secondFrom.split("-").map(Number)
    if (term === "second") return { start: iso(new Date(year, month - 1, day)), end: iso(new Date(year + 1, 2, 0)) }
    return { start: `${year}-03-01`, end: iso(new Date(year, month - 1, day - 1)) }
}
