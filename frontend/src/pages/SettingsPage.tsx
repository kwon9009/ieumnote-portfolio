import { useEffect, useState, type SubmitEvent } from "react"
import { useSearchParams } from "react-router"

import SealSettings from "../components/SealSettings"
import {
  ApiError,
  addCounselor,
  addSchool,
  backupNow,
  changeMyPassword,
  clearToken,
  exportBackup,
  getAssistantStatus,
  getBackups,
  getMe,
  getSystemState,
  listCounselors,
  listSchools,
  openBackupFolder,
  removeLlm,
  removeMyPin,
  removeStt,
  resetCounselorPassword,
  restoreFromBackup,
  saveMySettings,
  saveSchoolSettings,
  selectLlm,
  selectStt,
  setBackupDrive,
  setEngine,
  setLan,
  setMyPin,
  showRecoveryCode,
  startLlmDownload,
  startSttDownload,
  switchSchool,
  waitForRestart,
} from "../api"
import { clockText, dayText, todayISO } from "../format"
import { loadSettings, setSettings, useSettings } from "../settings"
import { TRIAL } from "../trial"
import type {
  AssistantStatus,
  BackupsOut,
  CounselorRow,
  JobState,
  ModelRow,
  SchoolRow,
  SettingsOut,
  SystemState,
} from "../types"

// 1학기는 3월 1일에 시작하므로 2학기는 3월 2일부터 12월 31일 사이
const MONTHS = [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
const DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
const MAX_PERIODS = 10
const two = (n: number) => String(n).padStart(2, "0")
const BRIEF_MS = 5000

// '저장했습니다.'를 5초 동안만 보여 준다
function useBrief(on: boolean, set: (next: boolean) => void) {
  useEffect(() => {
    if (!on) {
      return
    }
    const timer = window.setTimeout(() => set(false), BRIEF_MS)
    return () => window.clearTimeout(timer)
  }, [on, set])
}

// 다운로드와 설치 작업의 진행 상황
function Progress({ job }: { job: JobState }) {
  if (job.running)
    return (
      <p className="settings-progress">
        <progress value={job.progress ?? undefined} max={100} />{" "}
        <span className="muted">{job.message}</span>
      </p>
    )
  if (job.error) return <p className="form-error">{job.error}</p>
  if (job.done)
    return (
      <p className="muted" role="status">
        {job.message}
      </p>
    )
  return null
}

// 운영체제가 알려 주는 램은 실제보다 조금 작다(8GB PC에서 7.4). 반올림하면 '램 부족'이 잘못 붙으므로 올림한다
function ramShown(ramGb: number): number {
  return Math.ceil(ramGb)
}

// AI 모델과 음성 인식 모델의 목록. ramGb는 이음노트가 실행 중인 PC의 램이고, 부족해도 받을 수는 있다
function ModelList({
  models,
  job,
  ramGb,
  onDownload,
  onSelect,
  onRemove,
}: {
  models: ModelRow[]
  job: JobState
  ramGb: number | null
  onDownload: (key: string) => void
  onSelect: (key: string) => void
  onRemove: (key: string) => void
}) {
  return (
    <table className="settings-models">
      <tbody>
        {models.map((row) => (
          <tr key={row.key} className={row.selected ? "selected" : ""}>
            <td>
              <strong>{row.label}</strong>{" "}
              <span className="muted">
                {row.desc} {(row.size / 2 ** 30).toFixed(1)}GB
              </span>
              {ramGb !== null && row.ram > ramShown(ramGb) && (
                <span className="settings-ram-short"> 램 부족</span>
              )}
            </td>
            <td>
              {row.ready && row.selected && <span className="muted">쓰는 중</span>}
              {row.ready && !row.selected && (
                <button type="button" className="line-button" onClick={() => onSelect(row.key)}>
                  이 모델 쓰기
                </button>
              )}
              {!row.ready && job.running && job.target === row.key && (
                <span className="muted">다운로드 중…</span>
              )}
              {!row.ready && !(job.running && job.target === row.key) && (
                <button
                  type="button"
                  className="line-button"
                  disabled={job.running}
                  onClick={() => onDownload(row.key)}
                >
                  다운로드
                </button>
              )}
            </td>
            <td>
              {row.ready && !row.selected && (
                <button type="button" className="link-button" onClick={() => onRemove(row.key)}>
                  삭제
                </button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// 마지막 교시의 55분 뒤(수업 45분, 쉬는 시간 10분). 23:59를 넘지 않는다
function nextClock(last: string): string {
  const total = Math.min(
    Number(last.slice(0, 2)) * 60 + Number(last.slice(3, 5)) + 55,
    23 * 60 + 59,
  )
  return `${two(Math.floor(total / 60))}:${two(total % 60)}`
}

function failText(err: unknown): string {
  return err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."
}

// '설정'(scope="school")과 '내 정보'(scope="me")가 함께 쓰는 화면
// 설정은 왼쪽 목록에서 고른 구역 하나를 보여 주고, 내 정보는 양식 셋을 모두 보여 준다. 저장은 구역마다 따로 한다
function SettingsPage({ scope }: { scope: "school" | "me" }) {
  const settings = useSettings()
  const [searchParams, setSearchParams] = useSearchParams()
  const today = todayISO()
  // 적는 중에 서버 값으로 덮지 않도록 한 번만 채운다
  const [filled, setFilled] = useState<SettingsOut | null>(null)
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
  useBrief(schoolDone, setSchoolDone)
  useBrief(meDone, setMeDone)
  const [ai, setAi] = useState<AssistantStatus | null>(null) // 서버의 .env(LLM_URL, LLM_MODEL)에서 정한다
  useEffect(() => {
    getAssistantStatus()
      .then(setAi)
      .catch(() =>
        setAi({
          available: false,
          model: "",
          reason: "AI 도우미 상태를 불러오지 못했습니다.",
          label: null,
        }),
      )
  }, [])
  // 관리자만 상담사 계정을 관리한다
  const [isAdmin, setIsAdmin] = useState(false)
  const [rows, setRows] = useState<CounselorRow[]>([])
  const [newEmail, setNewEmail] = useState("")
  const [newName, setNewName] = useState("")
  const [newRole, setNewRole] = useState<"counselor" | "admin">("counselor")
  const [newPassword, setNewPassword] = useState("")
  const [accountDone, setAccountDone] = useState("")
  const [accountError, setAccountError] = useState("")
  const [current, setCurrent] = useState("")
  const [mine, setMine] = useState("")
  const [mineAgain, setMineAgain] = useState("")
  const [mineDone, setMineDone] = useState("")
  const [mineError, setMineError] = useState("")
  // 본인 확인은 지금 PIN으로, PIN이 없으면 계정 비밀번호로 한다
  const [hasPin, setHasPin] = useState(false)
  const [pinCurrent, setPinCurrent] = useState("")
  const [pinForgot, setPinForgot] = useState(false) // PIN을 잊었으면 계정 비밀번호로 확인한다
  const [pinNew, setPinNew] = useState("")
  const [pinAgain, setPinAgain] = useState("")
  const [pinDone, setPinDone] = useState("")
  const [pinError, setPinError] = useState("")
  useEffect(() => {
    getMe()
      .then((me) => {
        setIsAdmin(me.role === "admin")
        setHasPin(me.has_pin)
        if (me.role === "admin")
          listCounselors()
            .then(setRows)
            .catch(() => undefined)
      })
      .catch(() => undefined)
  }, [])

  // 설치형에서만 받는다. 작업이 도는 동안 2초마다 다시 묻는다
  const [sys, setSys] = useState<SystemState | null>(null)
  const [schools, setSchools] = useState<SchoolRow[]>([])
  const [recoveryCode, setRecoveryCode] = useState("")
  const [pcDone, setPcDone] = useState("")
  const [pcError, setPcError] = useState("")
  const [jobError, setJobError] = useState("")
  const [restarting, setRestarting] = useState("")
  const busy = Boolean(sys && (sys.stt.job.running || sys.ai.job.running || sys.ai.loading))
  useEffect(() => {
    let alive = true
    const load = () =>
      getSystemState()
        .then((state) => {
          if (alive) setSys(state)
        })
        .catch(() => undefined)
    load()
    const timer = window.setInterval(load, busy ? 2000 : 15000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [busy])
  useEffect(() => {
    if (sys?.installed && isAdmin)
      listSchools()
        .then(setSchools)
        .catch(() => undefined)
  }, [sys?.installed, isAdmin])
  const aiReady = Boolean(sys?.ai.ready)
  // 교내망의 다른 기기에서 열었으면 '이 PC'가 아니다
  const pcName = ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname)
    ? "이 PC"
    : "이음노트를 켠 PC"
  useEffect(() => {
    // 모델이나 엔진이 바뀌면 연결 상태도 다시 확인한다
    if (sys)
      getAssistantStatus()
        .then(setAi)
        .catch(() => undefined)
  }, [aiReady, sys?.ai.running, sys?.ai.loading])

  const [backups, setBackups] = useState<BackupsOut | null>(null)
  const [drive, setDrive] = useState("")
  const [backupDone, setBackupDone] = useState("")
  const [backupError, setBackupError] = useState("")
  const [backupBusy, setBackupBusy] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [restoreFile, setRestoreFile] = useState<File | null>(null)
  const [restoreEmail, setRestoreEmail] = useState("")
  const [restorePassword, setRestorePassword] = useState("")
  useEffect(() => {
    if (sys?.installed && isAdmin)
      getBackups()
        .then((got) => {
          setBackups(got)
          setDrive(got.default ? "" : got.folder)
        })
        .catch(() => undefined)
  }, [sys?.installed, isAdmin])

  async function restartThen(message: string) {
    setRestarting(message)
    await waitForRestart()
    clearToken()
    window.location.href = "/"
  }

  async function switchTo(row: SchoolRow) {
    if (!window.confirm(`${row.name}(으)로 변경합니다. 서버가 잠시 다시 켜지고 다시 로그인합니다.`))
      return
    setPcError("")
    setPcDone("")
    try {
      await switchSchool(row.slug)
      await restartThen(`${row.name}(으)로 변경 중…`)
    } catch (err) {
      setPcError(failText(err))
    }
  }

  async function newSchool() {
    const schoolName = window.prompt("새 학교 이름")
    if (!schoolName) return
    setPcError("")
    setPcDone("")
    try {
      const row = await addSchool(schoolName)
      setSchools([...schools, row])
      setPcDone(
        `${row.name}을(를) 만들었습니다. '이 학교로 변경'을 누르면 그 학교의 첫 등록 화면이 열립니다.`,
      )
    } catch (err) {
      setPcError(failText(err))
    }
  }

  async function recovery() {
    const password = window.prompt(
      "복구 코드를 보려면 관리자 비밀번호를 다시 넣으세요. 주변에 다른 사람이 없을 때 보세요.",
    )
    if (!password) return
    setPcError("")
    try {
      setRecoveryCode((await showRecoveryCode(password)).code)
    } catch (err) {
      setPcError(failText(err))
    }
  }

  async function toggleLan(on: boolean) {
    setPcError("")
    setPcDone("")
    try {
      const result = await setLan(on)
      if (result.restarting)
        await restartThen(on ? "교내망에서 열기를 켜는 중…" : "교내망에서 열기를 끄는 중…")
    } catch (err) {
      setPcError(failText(err))
    }
  }

  async function downloadStt(model?: string) {
    setJobError("")
    try {
      await startSttDownload(model)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function refreshSys() {
    try {
      setSys(await getSystemState())
    } catch {
      /* 다음 폴링에서 다시 받는다 */
    }
  }

  async function llmDownload(key: string) {
    setJobError("")
    try {
      await startLlmDownload(key)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function llmSelect(key: string) {
    setJobError("")
    try {
      await selectLlm(key)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function llmRemove(key: string) {
    if (!window.confirm("이 모델 파일을 삭제합니다. 다시 쓰려면 다시 다운로드해야 합니다.")) return
    setJobError("")
    try {
      await removeLlm(key)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function engineToggle(on: boolean) {
    setJobError("")
    try {
      await setEngine(on)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function sttSelect(model: string) {
    setJobError("")
    try {
      await selectStt(model)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function sttRemove(model: string) {
    if (!window.confirm("이 모델 폴더를 삭제합니다. 다시 쓰려면 다시 다운로드해야 합니다.")) return
    setJobError("")
    try {
      await removeStt(model)
      await refreshSys()
    } catch (err) {
      setJobError(failText(err))
    }
  }

  async function backupNowClick() {
    setBackupError("")
    setBackupDone("")
    setBackupBusy(true)
    try {
      await backupNow()
      setBackups(await getBackups())
      setBackupDone("백업했습니다.")
    } catch (err) {
      setBackupError(failText(err))
    } finally {
      setBackupBusy(false)
    }
  }

  async function exportClick() {
    setBackupError("")
    setBackupDone("")
    setBackupBusy(true)
    try {
      const fileName = await exportBackup()
      setBackups(await getBackups())
      setBackupDone(
        `${fileName} 파일을 다운로드했습니다. USB에 두고, 다른 PC에서는 '백업에서 가져오기'에 이 파일과 내 비밀번호를 넣으세요.`,
      )
    } catch (err) {
      setBackupError(failText(err))
    } finally {
      setBackupBusy(false)
    }
  }

  async function saveDrive() {
    setBackupError("")
    setBackupDone("")
    try {
      const result = await setBackupDrive(drive || null)
      if (result.restarting) await restartThen("백업 폴더 변경 중…")
    } catch (err) {
      setBackupError(failText(err))
    }
  }

  async function doRestore(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!restoreFile) return
    setBackupError("")
    setBackupDone("")
    setBackupBusy(true)
    try {
      const made = await restoreFromBackup(restoreFile, restoreEmail, restorePassword)
      setSchools(await listSchools())
      setRestoring(false)
      setRestoreFile(null)
      setRestoreEmail("")
      setRestorePassword("")
      setBackupDone(
        `${made.name}을(를) 가져왔습니다. '이 PC의 학교'에서 '이 학교로 변경'을 누르면 그 기록으로 들어갑니다.`,
      )
    } catch (err) {
      setBackupError(failText(err))
    } finally {
      setBackupBusy(false)
    }
  }

  async function addAccount(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setAccountError("")
    setAccountDone("")
    try {
      const row = await addCounselor({
        email: newEmail,
        name: newName,
        role: newRole,
        password: newPassword,
      })
      setRows([...rows, row])
      setNewEmail("")
      setNewName("")
      setNewPassword("")
      setNewRole("counselor")
      setAccountDone(`${row.name} 계정을 만들었습니다. 비밀번호는 본인에게 직접 전하세요.`)
    } catch (err) {
      setAccountError(failText(err))
    }
  }

  async function resetPassword(row: CounselorRow) {
    const password = window.prompt(`${row.name}(${row.email})의 새 비밀번호(8자 이상)`)
    if (!password) return
    setAccountError("")
    try {
      await resetCounselorPassword(row.id, password)
      setAccountDone(`${row.name}의 비밀번호를 변경했습니다.`)
    } catch (err) {
      setAccountError(failText(err))
    }
  }

  const pinByPassword = !hasPin || pinForgot

  async function savePin(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setPinError("")
    setPinDone("")
    if (pinNew !== pinAgain) {
      setPinError("두 PIN이 다릅니다.")
      return
    }
    try {
      await setMyPin(pinCurrent, pinNew)
      setPinCurrent("")
      setPinNew("")
      setPinAgain("")
      setPinForgot(false)
      setPinDone(hasPin ? "PIN을 변경했습니다." : "PIN을 저장했습니다. 잠금은 이제 PIN으로 풉니다.")
      setHasPin(true)
    } catch (err) {
      setPinError(failText(err))
    }
  }

  async function dropPin() {
    setPinError("")
    setPinDone("")
    if (!pinCurrent) {
      setPinError(
        pinByPassword
          ? "계정 비밀번호를 넣고 'PIN 삭제'를 누르세요."
          : "지금 PIN을 넣고 'PIN 삭제'를 누르세요.",
      )
      return
    }
    try {
      await removeMyPin(pinCurrent)
      setPinCurrent("")
      setPinNew("")
      setPinAgain("")
      setPinForgot(false)
      setHasPin(false)
      setPinDone("PIN을 삭제했습니다. 잠금은 비밀번호로 풉니다.")
    } catch (err) {
      setPinError(failText(err))
    }
  }

  async function changeMine(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setMineError("")
    setMineDone("")
    if (mine !== mineAgain) {
      setMineError("두 비밀번호가 다릅니다.")
      return
    }
    try {
      await changeMyPassword(current, mine)
      setCurrent("")
      setMine("")
      setMineAgain("")
      setMineDone("비밀번호를 변경했습니다.")
    } catch (err) {
      setMineError(failText(err))
    }
  }

  useEffect(() => {
    loadSettings(true) // 다른 PC에서 고쳤을 수 있어 새로 받는다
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
      setSettings(
        await saveSchoolSettings({
          name,
          wee,
          second_term_from: `${two(termMonth)}-${two(termDay)}`,
          periods,
        }),
      )
      setSchoolDone(true)
      // 학교 이름은 학교 목록에도 보인다
      if (sys?.installed && isAdmin)
        listSchools()
          .then(setSchools)
          .catch(() => undefined)
    } catch (err) {
      setSchoolError(failText(err))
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
      setSettings(
        await saveMySettings({ neis_category: category, neis_affiliation: affiliation.trim() }),
      )
      setMeDone(true)
    } catch (err) {
      setMeError(failText(err))
    } finally {
      setMeBusy(false)
    }
  }

  // [키, 이름]. 권한과 설치 방식에 따라 없는 구역은 목록에서도 뺀다
  // 고른 구역은 주소(?s=)에 남는다
  const sections: [string, string][] =
    scope === "me"
      ? // 체험판은 모두 같은 계정을 쓰므로 비밀번호와 PIN을 바꿀 수 없다
        [
          ["neis", "나이스 값"],
          ...(TRIAL
            ? []
            : ([
                ["password", "비밀번호"],
                ["pin", "잠금 PIN"],
              ] as [string, string][])),
        ]
      : [
          ["school", "학교"],
          ["seal", "직인"],
          ...(isAdmin ? [["accounts", "상담사 계정"] as [string, string]] : []),
          ["ai", "AI 도우미"],
          ...(sys?.installed ? [["stt", "음성 인식"] as [string, string]] : []),
          ...(sys?.installed && isAdmin
            ? ([
                ["backup", "백업"],
                ["pc", "이 PC의 학교"],
              ] as [string, string][])
            : []),
        ]
  const wanted = searchParams.get("s")
  const section = sections.some(([key]) => key === wanted) ? wanted : sections[0][0]
  const stacked = scope === "me"
  const shown = (key: string) =>
    sections.some(([one]) => one === key) && (stacked || section === key)
  const schoolActions = (
    <>
      <div className="settings-actions">
        <button type="submit" className="fill-button" disabled={schoolBusy}>
          저장
        </button>
        {settings?.school.updated_at && settings.school.updated_by && (
          <span className="muted settings-updated">
            최근 수정: {settings.school.updated_by} {dayText(settings.school.updated_at, today)}{" "}
            {clockText(settings.school.updated_at)}
          </span>
        )}
        <span className="settings-saved" role="status">
          {schoolDone ? "저장했습니다." : ""}
        </span>
      </div>
      {schoolError && <p className="form-error">{schoolError}</p>}
    </>
  )

  return (
    <section className="settings" data-scope={scope}>
      {restarting && (
        <div className="relogin-backdrop restart-backdrop" role="status">
          <p className="restart-text">
            {restarting}
            <br />
            <span className="muted">서버가 다시 켜지면 로그인 화면이 열립니다(10초쯤).</span>
          </p>
        </div>
      )}
      <div className="exports-head">
        <h2>{scope === "me" ? "내 정보" : "설정"}</h2>
      </div>
      {filled === null ? (
        <p className="muted">불러오는 중…</p>
      ) : (
        <div className="settings-layout">
          {!stacked && (
            <nav className="settings-nav" aria-label="설정 구역">
              {sections.map(([key, label]) => (
                <button
                  type="button"
                  key={key}
                  className="chip settings-tab"
                  aria-pressed={section === key}
                  onClick={() => setSearchParams({ s: key }, { replace: true })}
                >
                  {label}
                </button>
              ))}
            </nav>
          )}
          <div className="settings-panel">
            {shown("school") && (
              <form className="settings-block settings-school" onSubmit={saveSchool}>
                <h3>학교</h3>
                <div className="settings-fields">
                  <label>
                    학교 이름
                    <input
                      className="settings-name"
                      value={name}
                      maxLength={60}
                      placeholder="예: 대전○○중학교"
                      onChange={(e) => {
                        setName(e.target.value)
                        setSchoolDone(false)
                      }}
                    />
                  </label>
                  <label>
                    Wee 설치
                    <select
                      className="settings-wee"
                      value={wee}
                      onChange={(e) => {
                        setWee(e.target.value)
                        setSchoolDone(false)
                      }}
                    >
                      {filled.options.wee.map((one) => (
                        <option key={one} value={one}>
                          {one}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    2학기 시작일
                    <span className="settings-term">
                      <select
                        aria-label="월"
                        value={termMonth}
                        onChange={(e) => changeMonth(Number(e.target.value))}
                      >
                        {MONTHS.map((month) => (
                          <option key={month} value={month}>
                            {month}
                          </option>
                        ))}
                      </select>
                      월
                      <select
                        aria-label="일"
                        value={termDay}
                        onChange={(e) => {
                          setTermDay(Number(e.target.value))
                          setSchoolDone(false)
                        }}
                      >
                        {days.map((day) => (
                          <option key={day} value={day}>
                            {day}
                          </option>
                        ))}
                      </select>
                      일
                    </span>
                  </label>
                </div>
                <h4 className="settings-sub">교시</h4>
                <div className="period-list" role="group" aria-label="교시">
                  {periods.map((clock, index) => (
                    <label key={index} className="period-item">
                      {index + 1}교시
                      <input
                        type="time"
                        value={clock}
                        required
                        onChange={(e) => changePeriod(index, e.target.value)}
                      />
                    </label>
                  ))}
                  <span className="period-buttons">
                    <button
                      type="button"
                      className="line-button"
                      disabled={periods.length >= MAX_PERIODS}
                      onClick={() => {
                        setPeriods([...periods, nextClock(periods[periods.length - 1] ?? "09:00")])
                        setSchoolDone(false)
                      }}
                    >
                      교시 추가
                    </button>
                    <button
                      type="button"
                      className="line-button"
                      disabled={periods.length <= 1}
                      onClick={() => {
                        setPeriods(periods.slice(0, -1))
                        setSchoolDone(false)
                      }}
                    >
                      마지막 교시 삭제
                    </button>
                  </span>
                </div>
                {schoolActions}
              </form>
            )}
            {shown("seal") && <SealSettings />}
            {shown("neis") && (
              <form className="settings-block settings-me" onSubmit={saveMe}>
                <h3>나이스 값</h3>
                <div className="settings-fields">
                  <label>
                    상담분류
                    <select
                      className="settings-category"
                      value={category}
                      onChange={(e) => {
                        setCategory(e.target.value)
                        setMeDone(false)
                      }}
                    >
                      {filled.options.category.map((one) => (
                        <option key={one} value={one}>
                          {one}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    상담사소속
                    <input
                      className="settings-affiliation"
                      list="settings-affiliations"
                      value={affiliation}
                      maxLength={30}
                      required
                      onChange={(e) => {
                        setAffiliation(e.target.value)
                        setMeDone(false)
                      }}
                    />
                    <datalist id="settings-affiliations">
                      {filled.options.affiliation.map((one) => (
                        <option key={one} value={one} />
                      ))}
                    </datalist>
                  </label>
                </div>
                <div className="settings-actions">
                  <button type="submit" className="fill-button" disabled={meBusy}>
                    저장
                  </button>
                  <span className="settings-saved" role="status">
                    {meDone ? "저장했습니다." : ""}
                  </span>
                </div>
                {meError && <p className="form-error">{meError}</p>}
              </form>
            )}
            {shown("ai") && (
              <div className="settings-block settings-ai">
                <h3>AI 도우미</h3>
                <p
                  className={ai === null ? "muted" : ai.available ? "settings-ai-ok" : "form-error"}
                  data-available={ai?.available}
                >
                  {ai === null
                    ? "확인 중…"
                    : ai.available
                      ? `연결됨: ${ai.label ? `${ai.label} 모델` : ai.model}. 일지 초안과 축어록 요약을 이 PC 안에서 만듭니다. 학생 이름은 보내지 않습니다.`
                      : ai.reason}
                </p>
                {sys?.ai.bundled /* 설치형 PC와 시연 서버 */ && (
                  <>
                    <p className="muted settings-ram">
                      모델은 {pcName}에만 다운로드하고 그 안에서만 돕니다. 램이 넉넉할수록 큰 모델이
                      정확합니다.
                      {sys.ram_gb !== null && ` ${pcName}의 램은 ${ramShown(sys.ram_gb)}GB입니다.`}
                    </p>
                    <ModelList
                      models={sys.ai.models}
                      job={sys.ai.job}
                      ramGb={sys.ram_gb}
                      onDownload={llmDownload}
                      onSelect={llmSelect}
                      onRemove={llmRemove}
                    />
                    <div className="settings-actions">
                      <label className="settings-lan">
                        <input
                          type="checkbox"
                          checked={sys.ai.engine_on}
                          onChange={(e) => engineToggle(e.target.checked)}
                        />{" "}
                        AI 엔진 켜 두기
                      </label>
                      <span className="muted" role="status">
                        {sys.ai.loading
                          ? "켜는 중…(모델을 불러오는 데 10~30초)"
                          : sys.ai.running
                            ? "켜짐"
                            : sys.ai.selected
                              ? "꺼짐"
                              : "다운로드한 모델이 없습니다"}
                      </span>
                    </div>
                    <Progress job={sys.ai.job} />
                  </>
                )}
                {jobError && <p className="form-error">{jobError}</p>}
              </div>
            )}
            {shown("stt") && sys?.installed && (
              <div className="settings-block settings-stt-block">
                <h3>음성 인식</h3>
                <p className="muted settings-stt">
                  {sys.stt.ready
                    ? `${sys.stt.models.find((row) => row.key === sys.stt.selected)?.label ?? sys.stt.model} 모델을 씁니다. 축어록에서 바로 씁니다.`
                    : `모델이 아직 없습니다. 축어록을 쓰려면 하나를 다운로드하세요(인터넷 필요).`}
                </p>
                <ModelList
                  models={sys.stt.models}
                  job={sys.stt.job}
                  ramGb={sys.ram_gb}
                  onDownload={(key) => downloadStt(key)}
                  onSelect={sttSelect}
                  onRemove={sttRemove}
                />
                <Progress job={sys.stt.job} />
              </div>
            )}
            {shown("accounts") && isAdmin && (
              <div className="settings-block settings-accounts">
                <h3>상담사 계정</h3>
                <table>
                  <thead>
                    <tr>
                      <th>이메일</th>
                      <th>이름</th>
                      <th>역할</th>
                      <th>비밀번호</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.id}>
                        <td>{row.email}</td>
                        <td>{row.name}</td>
                        <td>{row.role === "admin" ? "관리자" : "상담사"}</td>
                        <td>
                          <button
                            type="button"
                            className="link-button"
                            onClick={() => resetPassword(row)}
                          >
                            비밀번호 변경
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <h4 className="settings-sub">계정 추가</h4>
                <form className="settings-fields settings-add" onSubmit={addAccount}>
                  <label>
                    이메일
                    <input
                      type="email"
                      value={newEmail}
                      required
                      onChange={(e) => setNewEmail(e.target.value)}
                    />
                  </label>
                  <label>
                    이름
                    <input
                      value={newName}
                      maxLength={50}
                      required
                      onChange={(e) => setNewName(e.target.value)}
                    />
                  </label>
                  <label>
                    역할
                    <select
                      value={newRole}
                      onChange={(e) => setNewRole(e.target.value as "counselor" | "admin")}
                    >
                      <option value="counselor">상담사</option>
                      <option value="admin">관리자</option>
                    </select>
                  </label>
                  <label>
                    처음 비밀번호
                    <input
                      type="password"
                      value={newPassword}
                      minLength={8}
                      autoComplete="new-password"
                      required
                      onChange={(e) => setNewPassword(e.target.value)}
                    />
                  </label>
                  <div className="settings-actions">
                    <button type="submit" className="fill-button">
                      계정 추가
                    </button>
                    <span className="muted" role="status">
                      {accountDone}
                    </span>
                  </div>
                </form>
                {accountError && <p className="form-error">{accountError}</p>}
              </div>
            )}
            {shown("password") && (
              <form className="settings-block settings-password" onSubmit={changeMine}>
                <h3>비밀번호</h3>
                <div className="settings-fields">
                  <label>
                    지금 비밀번호
                    <input
                      type="password"
                      value={current}
                      autoComplete="current-password"
                      required
                      onChange={(e) => setCurrent(e.target.value)}
                    />
                  </label>
                  <label>
                    새 비밀번호 (8자 이상)
                    <input
                      type="password"
                      value={mine}
                      minLength={8}
                      autoComplete="new-password"
                      required
                      onChange={(e) => setMine(e.target.value)}
                    />
                  </label>
                  <label>
                    새 비밀번호 확인
                    <input
                      type="password"
                      value={mineAgain}
                      minLength={8}
                      autoComplete="new-password"
                      required
                      onChange={(e) => setMineAgain(e.target.value)}
                    />
                  </label>
                </div>
                <div className="settings-actions">
                  <button type="submit" className="fill-button">
                    변경
                  </button>
                  <span className="muted" role="status">
                    {mineDone}
                  </span>
                </div>
                {mineError && <p className="form-error">{mineError}</p>}
              </form>
            )}
            {shown("pin") && (
              <form className="settings-block settings-pin" onSubmit={savePin}>
                <h3>잠금 PIN</h3>
                <p className="muted">
                  {hasPin
                    ? "PIN이 있습니다. 잠금은 PIN으로 풀고, 비밀번호로도 풀 수 있습니다."
                    : "PIN이 없습니다. 정해 두면 잠금을 숫자 PIN으로 풉니다. 처음 정할 때만 계정 비밀번호를 넣습니다."}
                </p>
                <div className="settings-fields">
                  {pinByPassword ? (
                    <label>
                      계정 비밀번호
                      <input
                        className="settings-pin-current"
                        type="password"
                        value={pinCurrent}
                        autoComplete="current-password"
                        required
                        onChange={(e) => setPinCurrent(e.target.value)}
                      />
                    </label>
                  ) : (
                    <label>
                      지금 PIN
                      <input
                        className="settings-pin-current"
                        type="password"
                        inputMode="numeric"
                        pattern="[0-9]*"
                        maxLength={6}
                        value={pinCurrent}
                        autoComplete="off"
                        required
                        onChange={(e) => setPinCurrent(e.target.value.replace(/[^0-9]/g, ""))}
                      />
                    </label>
                  )}
                  <label>
                    새 PIN (숫자 4~6자리)
                    <input
                      className="settings-pin-new"
                      type="password"
                      inputMode="numeric"
                      pattern="[0-9]*"
                      maxLength={6}
                      value={pinNew}
                      autoComplete="off"
                      required
                      onChange={(e) => setPinNew(e.target.value.replace(/[^0-9]/g, ""))}
                    />
                  </label>
                  <label>
                    새 PIN 확인
                    <input
                      className="settings-pin-new"
                      type="password"
                      inputMode="numeric"
                      pattern="[0-9]*"
                      maxLength={6}
                      value={pinAgain}
                      autoComplete="off"
                      required
                      onChange={(e) => setPinAgain(e.target.value.replace(/[^0-9]/g, ""))}
                    />
                  </label>
                </div>
                <div className="settings-actions">
                  <button type="submit" className="fill-button">
                    {hasPin ? "변경" : "저장"}
                  </button>
                  {hasPin && (
                    <button type="button" className="line-button" onClick={dropPin}>
                      PIN 삭제
                    </button>
                  )}
                  {hasPin && (
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => {
                        setPinForgot(!pinForgot)
                        setPinCurrent("")
                        setPinError("")
                      }}
                    >
                      {pinForgot ? "지금 PIN으로" : "PIN을 잊었어요"}
                    </button>
                  )}
                  <span className="muted" role="status">
                    {pinDone}
                  </span>
                </div>
                {pinError && <p className="form-error">{pinError}</p>}
              </form>
            )}
            {shown("backup") && sys?.installed && isAdmin && (
              <div className="settings-block settings-backup">
                <h3>백업</h3>
                <p className="muted">
                  켤 때와 날마다 한 번 자동으로 백업하고 14일치를 둡니다. 백업 파일은 암호화되어
                  있고, 다른 PC에서는 이 파일과 내 비밀번호로 복원합니다.
                </p>
                {backups && (
                  <>
                    <div className="settings-actions">
                      <span>백업 폴더: {backups.folder}</span>
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => openBackupFolder().catch(() => undefined)}
                      >
                        폴더 열기
                      </button>
                    </div>
                    <div className="settings-actions">
                      <label className="settings-lan">
                        USB에 백업
                        <select value={drive} onChange={(e) => setDrive(e.target.value)}>
                          <option value="">이 PC(기본 폴더)</option>
                          {backups.drives.map((one) => (
                            <option key={one.drive} value={one.drive}>
                              {one.drive} {one.label}
                            </option>
                          ))}
                          {!backups.default &&
                            !backups.drives.some((one) => one.drive === drive) &&
                            drive && <option value={drive}>{drive}</option>}
                        </select>
                      </label>
                      <button type="button" className="line-button" onClick={saveDrive}>
                        저장
                      </button>
                      <span className="muted">
                        USB를 고르면 그 안에 '이음노트 백업' 폴더를 만들어 거기에 둡니다. 서버가
                        잠시 다시 켜집니다.
                      </span>
                    </div>
                    <table className="settings-backups">
                      <tbody>
                        {backups.files.slice(0, 14).map((file) => (
                          <tr key={file.name}>
                            <td>
                              {file.at.slice(0, 10)} {file.at.slice(11, 16)}
                            </td>
                            <td>{file.kind}</td>
                            <td>{(file.size / 2 ** 20).toFixed(1)}MB</td>
                          </tr>
                        ))}
                        {backups.files.length === 0 && (
                          <tr>
                            <td className="muted">아직 백업이 없습니다.</td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </>
                )}
                <div className="settings-actions">
                  <button
                    type="button"
                    className="fill-button"
                    disabled={backupBusy}
                    onClick={backupNowClick}
                  >
                    지금 백업
                  </button>
                  <button
                    type="button"
                    className="line-button"
                    disabled={backupBusy}
                    onClick={exportClick}
                  >
                    백업 파일 내보내기
                  </button>
                  <button
                    type="button"
                    className="line-button"
                    onClick={() => setRestoring(!restoring)}
                  >
                    백업에서 가져오기
                  </button>
                  <span className="muted" role="status">
                    {backupDone}
                  </span>
                </div>
                {restoring && (
                  <form className="settings-fields settings-restore" onSubmit={doRestore}>
                    <label>
                      백업 파일(.inbak)
                      <input
                        type="file"
                        accept=".inbak"
                        required
                        onChange={(e) => setRestoreFile(e.target.files?.[0] ?? null)}
                      />
                    </label>
                    <label>
                      그 학교에서 쓰던 이메일
                      <input
                        type="email"
                        value={restoreEmail}
                        required
                        onChange={(e) => setRestoreEmail(e.target.value)}
                      />
                    </label>
                    <label>
                      비밀번호
                      <input
                        type="password"
                        value={restorePassword}
                        autoComplete="off"
                        required
                        onChange={(e) => setRestorePassword(e.target.value)}
                      />
                    </label>
                    <div className="settings-actions">
                      <button type="submit" className="fill-button" disabled={backupBusy}>
                        가져오기
                      </button>
                      <span className="muted">
                        새 학교로 더해집니다. 지금 학교의 기록은 그대로입니다.
                      </span>
                    </div>
                  </form>
                )}
                {backupError && <p className="form-error">{backupError}</p>}
              </div>
            )}
            {shown("pc") && sys?.installed && isAdmin && (
              <div className="settings-block settings-pc">
                <h3>이 PC의 학교</h3>
                <table className="settings-schools">
                  <tbody>
                    {schools.map((row) => (
                      <tr key={row.slug}>
                        <td>{row.name}</td>
                        <td>
                          {!row.current && (
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => switchTo(row)}
                            >
                              이 학교로 변경
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="settings-actions">
                  <button type="button" className="line-button" onClick={newSchool}>
                    새 학교
                  </button>
                  <button type="button" className="line-button" onClick={recovery}>
                    복구 코드 보기
                  </button>
                  <label className="settings-lan">
                    <input
                      type="checkbox"
                      checked={sys.school?.lan ?? false}
                      onChange={(e) => toggleLan(e.target.checked)}
                    />{" "}
                    교내망에서 열기
                  </label>
                  {sys.lan_url && <span className="muted">학생 기기: {sys.lan_url}</span>}
                </div>
                {recoveryCode && (
                  <p className="setup-code">
                    {recoveryCode}{" "}
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => setRecoveryCode("")}
                    >
                      닫기
                    </button>
                  </p>
                )}
                {pcDone && (
                  <p className="muted" role="status">
                    {pcDone}
                  </p>
                )}
                {pcError && <p className="form-error">{pcError}</p>}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

export default SettingsPage
