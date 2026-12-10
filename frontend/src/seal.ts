import { useEffect, useSyncExternalStore } from "react"

import { fetchSeal, logSealUse } from "./api"
import { useSettings } from "./settings"

// 서류의 직인 그림 (F25-q, 결정 157, 피드백 15번): 학교 설정에 올려 둔 직인 그림을 서류 맺음 부분의 '학교장' 자리에 넣어 인쇄한다.
// 이 저장소는 세 가지를 맡는다.
//   1. 그림: 학교 설정에 직인 그림이 있으면 한 번 받아 브라우저 안 주소(blob)로 둔다. 그림이 바뀌면(올린 때가 달라지면) 다시 받는다.
//   2. 고르기: 지금 화면의 서류에 직인을 넣을지('직인 포함'). 처음 값은 늘 '넣지 않음'이고 화면을 떠나면 풀린다. 서류마다 그때그때 고른다.
//   3. 인쇄: 직인을 넣어 인쇄할 때는 먼저 서버에 기록을 남기고(접속기록 print_seal), 그 요청이 끝난 뒤에만 종이에 찍는다.
//      '인쇄' 버튼을 거치지 않은 인쇄(Ctrl+P)에는 직인이 찍히지 않고 전처럼 '(직인)' 글자가 찍힌다(index.css의 html.seal-armed).
// 근거: 「국립 각급 학교 관인규칙」 제10조는 인영을 인쇄해 쓰려면 기관장의 승인을 받고 사용 명세를 관리대장에 적게 한다.
// 승인과 대장은 학교의 일이다. 프로그램은 기본으로 넣지 않고, 넣어 인쇄한 일을 빠짐없이 남기는 것까지 맡는다
type SealState = { url: string | null; chosen: boolean }

const ARMED = "seal-armed" // 이 클래스가 <html>에 있는 동안에만 직인 그림이 종이에 찍힌다

let url: string | null = null // 받아 둔 직인 그림의 주소
let loadedFor: string | null = null // 그 그림을 올린 때(설정의 uploaded_at). 다르면 다시 받는다
let wanted: string | null = null // 설정이 마지막으로 알려 준 '올린 때'. 받는 사이에 바뀌었는지 볼 때 쓴다
let loading: Promise<void> | null = null
let again = false // 받는 사이에 그림이 바뀌었다고 설정 화면이 알려 왔다(reloadSeal). 받기가 끝나면 한 번 더 받는다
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

// 설정이 알려 준 그림(올린 때)으로 맞춘다. 없으면 버리고, 달라졌으면 다시 받는다. 받지 못하면 조용히 '그림 없음'으로 둔다(서류는 전처럼 '(직인)' 글자)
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
            if (again) { // 받는 사이에 그림이 바뀌었다: 이 그림은 버리고 아래에서 다시 받는다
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
            // 받는 사이에 그림을 지웠거나 바꿨으면 그쪽으로 다시 맞춘다
            if (wanted === null) {
                if (url !== null || loadedFor !== null) drop()
            } else if (wanted !== asked || again) {
                again = false
                loadedFor = null
                sync(wanted)
            }
        })
}

// 설정 화면이 그림을 방금 올렸거나 바꿨을 때 부른다. 서버가 적는 '올린 때'는 초까지라, 같은 초 안에 그림을 바꾸면 그 값만으로는 달라진 줄 모른다.
// 그래서 받아 둔 그림을 믿지 않고 다시 받는다
export function reloadSeal(uploadedAt: string | null) {
    if (loading !== null) again = true
    if (url !== null) URL.revokeObjectURL(url)
    url = null
    loadedFor = null
    emit()
    sync(uploadedAt)
}

// 서류의 맺음 부분(DocClosing), '인쇄' 버튼(PrintButton, PrintRange), 설정 화면이 같이 본다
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

// 직인을 넣어 인쇄한다: 기록을 남긴 뒤에 인쇄 창을 연다. 기록하지 못하면 던지고(부른 쪽이 문구를 보여 준다) 인쇄 창을 열지 않는다.
// 인쇄 창이 닫히면(afterprint) 다시 잠근다. 다음 인쇄도 기록을 거쳐야 직인이 찍힌다
export const SEAL_PRINT_FAILED = "직인을 넣어 인쇄하지 못했습니다. 다시 눌러 주세요."

export async function printWithSeal(title: string): Promise<void> {
    await logSealUse(title.trim().slice(0, 60) || "서류") // 서버가 받는 서류 이름은 60자까지(schemas/settings.py의 DocumentName)
    document.documentElement.classList.add(ARMED)
    window.addEventListener("afterprint", disarm, { once: true })
    window.print()
}
