import { useEffect, useSyncExternalStore } from "react"

import { fetchSeal, logSealUse } from "./api"
import { useSettings } from "./settings"

// 학교 설정에 올린 직인 그림을 서류에 넣어 인쇄한다
// 그림은 한 번만 받아 두고, 인쇄 기록을 남긴 동안에만 종이에 찍히게 한다
type SealState = { url: string | null; chosen: boolean }

const ARMED = "seal-armed" // <html>에 이 클래스가 있는 동안에만 직인이 찍힌다

let url: string | null = null
let loadedFor: string | null = null // 받아 둔 그림의 uploaded_at. 다르면 다시 받는다
let wanted: string | null = null // 설정이 마지막으로 알려 준 uploaded_at
let loading: Promise<void> | null = null
let again = false // 받는 중에 그림이 바뀌어 한 번 더 받아야 하는지
let chosen = false
let state: SealState = { url, chosen }
const listeners = new Set<() => void>()

function emit() {
    state = { url, chosen }
    for (const listener of listeners) listener()
}

function subscribe(listener: () => void) {
    listeners.add(listener)
    return () => { listeners.delete(listener) }
}

function snapshot() {
    return state
}

function disarm() {
    document.documentElement.classList.remove(ARMED)
}

function drop() {
    if (url !== null) URL.revokeObjectURL(url)
    url = null
    loadedFor = null
    again = false
    chosen = false
    disarm()
    emit()
}

// 받지 못하면 그림 없이 "(직인)" 글자만 인쇄한다
function sync(uploadedAt: string | null) {
    wanted = uploadedAt
    if (uploadedAt === null) {
        if (url !== null || loadedFor !== null) drop()
        return
    }
    if (uploadedAt === loadedFor || loading !== null) return
    const asked = uploadedAt
    loading = fetchSeal()
        .then((next) => {
            if (again) {
                URL.revokeObjectURL(next)
                return
            }
            if (url !== null) URL.revokeObjectURL(url)
            url = next
            loadedFor = asked
        })
        .catch(() => undefined)
        .finally(() => {
            loading = null
            emit()
            // 받는 중에 그림을 지웠거나 바꿨으면 다시 맞춘다
            if (wanted === null) {
                if (url !== null || loadedFor !== null) drop()
            } else if (wanted !== asked || again) {
                again = false
                loadedFor = null
                sync(wanted)
            }
        })
}

// uploaded_at은 초 단위라 같은 초에 바꾸면 구분할 수 없어, 항상 다시 받는다
export function reloadSeal(uploadedAt: string | null) {
    if (loading !== null) again = true
    if (url !== null) URL.revokeObjectURL(url)
    url = null
    loadedFor = null
    emit()
    sync(uploadedAt)
}

export function useSeal(): SealState {
    const uploadedAt = useSettings()?.school.seal?.uploaded_at ?? null
    const value = useSyncExternalStore(subscribe, snapshot, snapshot)
    useEffect(() => {
        sync(uploadedAt)
    }, [uploadedAt, value.url])
    return value
}

export function setSealChosen(on: boolean) {
    if (chosen === on) return
    chosen = on
    if (!on) disarm()
    emit()
}

// 접속기록을 남긴 뒤에 인쇄 창을 연다. 기록에 실패하면 인쇄하지 않는다
export const SEAL_PRINT_FAILED = "직인을 넣어 인쇄하지 못했습니다. 다시 눌러 주세요."

export async function printWithSeal(title: string): Promise<void> {
    await logSealUse(title.trim().slice(0, 60) || "서류") // 서버가 받는 이름은 60자까지
    document.documentElement.classList.add(ARMED)
    window.addEventListener("afterprint", disarm, { once: true })
    window.print()
}
