import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, getAssistantStatus, saveMySettings, saveSchoolSettings } from "../api"
import { clockText, dayText, todayISO } from "../format"
import { loadSettings, setSettings, useSettings } from "../settings"
import type { AssistantStatus, SettingsOut } from "../types"

// 학교 설정 (F14-a, 결정 78): '관리' 창의 '학교 설정' → 이 화면. 위 칸은 학교 공용(학교 이름 · Wee 설치 · 2학기 시작일 · 교시 시각 — 다른 상담사에게도 같다),
// 아래 칸은 내 나이스 값(상담분류 · 상담사소속 — 내 나이스 파일에만). 칸마다 따로 저장한다. 보기 값은 서버가 준다(가이드 p.129, 결정 75).
// 지금까지 브라우저가 기억하던 값(나이스 값 셋 · 확인서의 학교 이름)이 여기로 왔다 — PC를 바꿔도 같다
const MONTHS = [3, 4, 5, 6, 7, 8, 9, 10, 11, 12] // 2학기 시작은 1학기(3월 1일) 뒤 — 3월 2일부터 12월 31일 사이
const DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
const MAX_PERIODS = 10
const two = (n: number) => String(n).padStart(2, "0")

// 교시를 더할 때의 시각: 마지막 교시 55분 뒤(수업 45분 + 쉬는 시간 10분 꼴), 밤 11시 59분을 넘지 않게
function nextClock(last: string): string {
    const total = Math.min(Number(last.slice(0, 2)) * 60 + Number(last.slice(3, 5)) + 55, 23 * 60 + 59)
    return `${two(Math.floor(total / 60))}:${two(total % 60)}`
}

function SettingsPage() {
    const settings = useSettings()
    const today = todayISO()
    const [filled, setFilled] = useState<SettingsOut | null>(null) // 칸을 채운 설정 — 한 번만 채운다(적는 중에 서버 값으로 덮지 않게)
    const [name, setName] = useState("")
    const [wee, setWee] = useState("")
    const [termMonth, setTermMonth] = useState(9)
    const [termDay, setTermDay] = useState(1)
    const [periods, setPeriods] = useState<string[]>([])
    const [category, setCategory] = useState("")
    const [affiliation, setAffiliation] = useState("")
    const [schoolBusy, setSchoolBusy] = useState(false)
    const [schoolDone, setSchoolDone] = useState(false)
    const [schoolError, setSchoolError] = useState("")
    const [meBusy, setMeBusy] = useState(false)
    const [meDone, setMeDone] = useState(false)
    const [meError, setMeError] = useState("")
    const [ai, setAi] = useState<AssistantStatus | null>(null) // AI 도우미 연결 상태 (F13) — 보기만. 설정은 서버의 .env(LLM_URL · LLM_MODEL)
    useEffect(() => {
        getAssistantStatus().then(setAi).catch(() => setAi({ available: false, model: "", reason: "AI 도우미 상태를 받지 못했습니다." }))
    }, [])

    useEffect(() => {
        loadSettings(true) // 열 때 새로 받는다 — 다른 PC · 다른 상담사가 고친 값
    }, [])

    useEffect(() => {
        if (settings === null || filled !== null) {
            return
        }
        setFilled(settings)
        setName(settings.school.name)
        setWee(settings.school.wee)
        const [month, day] = settings.school.second_term_from.split("-").map(Number)
        setTermMonth(month)
        setTermDay(day)
        setPeriods(settings.school.periods)
        setCategory(settings.me.neis_category)
        setAffiliation(settings.me.neis_affiliation)
    }, [settings, filled])

    const maxDay = DAYS_IN_MONTH[termMonth - 1]
    const days = Array.from({ length: maxDay }, (_, i) => i + 1)

    function changeMonth(month: number) {
        setTermMonth(month)
        setTermDay((day) => Math.min(day, DAYS_IN_MONTH[month - 1]))
        setSchoolDone(false)
    }

    function changePeriod(index: number, clock: string) {
        setPeriods(periods.map((one, i) => (i === index ? clock : one)))
        setSchoolDone(false)
    }

    async function saveSchool(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault()
        if (schoolBusy) {
            return
        }
        setSchoolBusy(true)
        setSchoolError("")
        setSchoolDone(false)
        try {
            setSettings(await saveSchoolSettings({ name, wee, second_term_from: `${two(termMonth)}-${two(termDay)}`, periods }))
            setSchoolDone(true)
        } catch (err) {
            setSchoolError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        } finally {
            setSchoolBusy(false)
        }
    }

    async function saveMe(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault()
        if (meBusy) {
            return
        }
        setMeBusy(true)
        setMeError("")
        setMeDone(false)
        try {
            setSettings(await saveMySettings({ neis_category: category, neis_affiliation: affiliation.trim() }))
            setMeDone(true)
        } catch (err) {
            setMeError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        } finally {
            setMeBusy(false)
        }
    }

    return (
        <section className="settings">
            <div className="exports-head">
                <h2>학교 설정</h2>
            </div>
            {filled === null ? (
                <p className="muted">불러오는 중…</p>
            ) : (
                <>
                    <form className="settings-block settings-school" onSubmit={saveSchool}>
                        <h3>학교</h3>
                        <div className="settings-fields">
                            <label>
                                학교 이름
                                <input className="settings-name" value={name} maxLength={60} placeholder="예: 대전○○중학교" onChange={(e) => { setName(e.target.value); setSchoolDone(false) }} />
                            </label>
                            <label>
                                Wee 설치
                                <select className="settings-wee" value={wee} onChange={(e) => { setWee(e.target.value); setSchoolDone(false) }}>
                                    {filled.options.wee.map((one) => <option key={one} value={one}>{one}</option>)}
                                </select>
                            </label>
                            <label>
                                2학기 시작일
                                <span className="settings-term">
                                    <select aria-label="월" value={termMonth} onChange={(e) => changeMonth(Number(e.target.value))}>
                                        {MONTHS.map((month) => <option key={month} value={month}>{month}</option>)}
                                    </select>
                                    월
                                    <select aria-label="일" value={termDay} onChange={(e) => { setTermDay(Number(e.target.value)); setSchoolDone(false) }}>
                                        {days.map((day) => <option key={day} value={day}>{day}</option>)}
                                    </select>
                                    일
                                </span>
                            </label>
                        </div>
                        <h3>교시</h3>
                        <div className="period-list" role="group" aria-label="교시">
                            {periods.map((clock, index) => (
                                <label key={index} className="period-item">
                                    {index + 1}교시
                                    <input type="time" value={clock} required onChange={(e) => changePeriod(index, e.target.value)} />
                                </label>
                            ))}
                            <span className="period-buttons">
                                <button type="button" className="line-button" disabled={periods.length >= MAX_PERIODS} onClick={() => { setPeriods([...periods, nextClock(periods[periods.length - 1] ?? "09:00")]); setSchoolDone(false) }}>교시 추가</button>
                                <button type="button" className="line-button" disabled={periods.length <= 1} onClick={() => { setPeriods(periods.slice(0, -1)); setSchoolDone(false) }}>마지막 교시 삭제</button>
                            </span>
                        </div>
                        <div className="settings-actions">
                            <button type="submit" className="fill-button" disabled={schoolBusy}>저장</button>
                            <span className="muted" role="status">{schoolDone ? "저장했습니다." : ""}</span>
                            {settings?.school.updated_at && settings.school.updated_by && (
                                <span className="muted settings-updated">최근 수정: {settings.school.updated_by} {dayText(settings.school.updated_at, today)} {clockText(settings.school.updated_at)}</span>
                            )}
                        </div>
                        {schoolError && <p className="form-error">{schoolError}</p>}
                    </form>
                    <form className="settings-block settings-me" onSubmit={saveMe}>
                        <h3>내 나이스 값</h3>
                        <div className="settings-fields">
                            <label>
                                상담분류
                                <select className="settings-category" value={category} onChange={(e) => { setCategory(e.target.value); setMeDone(false) }}>
                                    {filled.options.category.map((one) => <option key={one} value={one}>{one}</option>)}
                                </select>
                            </label>
                            <label>
                                상담사소속
                                <input className="settings-affiliation" list="settings-affiliations" value={affiliation} maxLength={30} required onChange={(e) => { setAffiliation(e.target.value); setMeDone(false) }} />
                                <datalist id="settings-affiliations">{filled.options.affiliation.map((one) => <option key={one} value={one} />)}</datalist>
                            </label>
                        </div>
                        <div className="settings-actions">
                            <button type="submit" className="fill-button" disabled={meBusy}>저장</button>
                            <span className="muted" role="status">{meDone ? "저장했습니다." : ""}</span>
                        </div>
                        {meError && <p className="form-error">{meError}</p>}
                    </form>
                    <div className="settings-block settings-ai">
                        <h3>AI 도우미</h3>
                        <p className={ai === null ? "muted" : ai.available ? "settings-ai-ok" : "form-error"} data-available={ai?.available}>
                            {ai === null ? "확인 중…" : ai.available ? `연결됨 (${ai.model}). 일지 초안과 축어록 요약을 이 PC 안에서 만듭니다. 학생 이름은 보내지 않습니다.` : ai.reason}
                        </p>
                    </div>
                </>
            )}
        </section>
    )
}

export default SettingsPage
