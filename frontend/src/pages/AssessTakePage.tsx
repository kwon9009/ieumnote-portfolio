import { useEffect, useState, type ReactNode, type SubmitEvent } from "react"
import { Navigate, useNavigate, useParams } from "react-router"

import {
  ApiError,
  clearTakeToken,
  enterTrial,
  getMe,
  getRunForm,
  getSavedEmail,
  getTakeToken,
  login,
  saveAnswer,
  saveGate,
  submitRun,
  takeAnswer,
  takeForm,
  takeStatus,
  takeSubmit,
} from "../api"
import { endTestMode, startTestMode } from "../testMode"
import { TRIAL } from "../trial"
import type { AnswerIn, RunForm } from "../types"

// 한 문항에서 고른 것. '다음'을 누를 때 서버에 보낸다
type Draft = { value: number | null; note: string }

const EMPTY_DRAFT: Draft = { value: null, note: "" }

const TAKE_POLL_MS = 15_000 // 학생 기기에서 검사를 계속해도 되는지 묻는 간격

// 학생이 답하는 화면. 상담사 레이아웃 밖이라 메뉴가 없다
// 위기 응답이 있어도 화면은 똑같이 넘어간다. 점수와 위기 여부는 서버가 보내지 않는다
// 문항을 받으면 이 탭은 검사 모드(testMode.ts)가 되어, 새로고침해도 이 화면에서 이어서 답한다
// device: 학생 기기에서 코드로 연 검사. 로그인 대신 실시 토큰을 쓰고 검사 모드는 없다
function AssessTakePage({ device = false }: { device?: boolean }) {
  const { runId = "" } = useParams() // 학생 기기(/take)에서는 비어 있다
  const [form, setForm] = useState<RunForm | null>(null) // null이면 불러오는 중
  const [loadError, setLoadError] = useState("")
  // 안내, 먼저 묻는 질문, 문항, 마침
  const [step, setStep] = useState<"intro" | "gate" | "items" | "done">("intro")
  // 문항보다 먼저 묻는 질문의 답. 이어서 묻는 보기가 아니면 문항 없이 제출한다
  const [gateValue, setGateValue] = useState<number | null>(null)
  const [index, setIndex] = useState(0) // 0부터
  // 문항 번호별로 고른 것. 이전 문항으로 돌아가도 남는다
  const [drafts, setDrafts] = useState<Record<number, Draft>>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [exiting, setExiting] = useState(false) // 비밀번호 칸을 열었는지
  const [ended, setEnded] = useState(false) // 비밀번호를 확인해 검사 모드를 끝냈는지
  // 실시 토큰이 없거나 끊겨 코드 입력 화면으로 보내야 할 때. notice는 그 화면에 보여 줄 이유
  const [lost, setLost] = useState<{ notice?: string } | null>(null)

  useEffect(() => {
    async function load() {
      if (device && getTakeToken() === null) {
        setLost({}) // 코드를 넣지 않고 주소를 직접 연 경우
        return
      }
      try {
        const loaded = device ? await takeForm() : await getRunForm(runId)
        if (!device) {
          startTestMode(runId) // 이제 상담사 화면으로 돌아가려면 비밀번호가 필요하다
        }
        // 저장된 답을 되살리고, 답하지 않은 첫 문항부터 연다
        const restored: Record<number, Draft> = {}
        for (const saved of loaded.answers) {
          restored[saved.no] = { value: saved.value, note: saved.note ?? "" } // 건너뛴 문항은 value가 null
        }
        setDrafts(restored)
        const savedGate = loaded.gate?.value ?? null
        setGateValue(savedGate)
        if (loaded.answers.length > 0) {
          const savedNos = new Set(loaded.answers.map((saved) => saved.no))
          const firstOpen = loaded.items.findIndex((item) => !savedNos.has(item.no)) // 없으면 -1
          // 모두 저장했는데 제출 전이면 마지막 문항
          setIndex(firstOpen === -1 ? loaded.items.length - 1 : firstOpen)
          setStep("items") // 이미 시작한 검사는 안내를 건너뛴다
        }
        if (loaded.gate && savedGate !== null) {
          // 제출이 끊겼으면 그 질문을 다시 보여 주고 '다음'으로 제출한다
          setStep(loaded.gate.continue_values.includes(savedGate) ? "items" : "gate")
        }
        setForm(loaded)
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setStep("done") // 마친 뒤 새로고침한 경우
        } else if (device && err instanceof ApiError && err.status === 401) {
          // 코드를 다시 만들었거나 시간이 지나 토큰을 쓸 수 없다
          clearTakeToken()
          setLost({ notice: err.message })
        } else {
          setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        }
      }
    }
    load()
  }, [runId, device])

  // 답하는 중에 창을 닫거나 새로고침하면 브라우저가 한 번 묻는다
  const answering = form !== null && step !== "done" && !ended
  useEffect(() => {
    if (!answering) {
      return
    }
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault()
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [answering])

  // 상담사가 세션을 닫거나 코드를 다시 만들었으면 검사 화면을 닫는다
  // 학생이 화면을 켜 둔 채 떠나면 다음 학생이 그 답을 넘겨 볼 수 있다
  const watching = device && form !== null && step !== "done" && lost === null
  useEffect(() => {
    if (!watching) {
      return
    }
    let stale = false // 화면을 떠난 뒤에 온 응답은 버린다
    async function ask() {
      try {
        await takeStatus()
      } catch (err) {
        if (!stale && err instanceof ApiError && err.status === 401) {
          clearTakeToken()
          setLost({ notice: err.message })
        }
      }
    }
    function whenShown() {
      if (document.visibilityState === "visible") {
        ask()
      }
    }
    const timer = setInterval(ask, TAKE_POLL_MS)
    document.addEventListener("visibilitychange", whenShown)
    return () => {
      stale = true
      clearInterval(timer)
      document.removeEventListener("visibilitychange", whenShown)
    }
  }, [watching])

  const openExit = device ? undefined : () => setExiting(true) // 학생 기기에는 종료 버튼이 없다

  if (lost !== null) {
    return <Navigate to="/go" replace state={lost} />
  }
  if (ended) {
    return <TestModeEnded runId={runId} />
  }
  if (exiting) {
    return (
      <TakeFrame>
        <CounselorExit
          finished={step === "done"}
          onCancel={() => setExiting(false)}
          onUnlocked={() => setEnded(true)}
        />
      </TakeFrame>
    )
  }
  if (loadError) {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body">
          <p className="form-error">{loadError}</p>
        </div>
      </TakeFrame>
    )
  }
  if (step === "done") {
    // 점수와 결과는 보여 주지 않는다
    return (
      <TakeFrame progress={1} onExit={openExit}>
        <div className="take-body">
          <p className="take-question">다 마쳤어요. 끝까지 해 줘서 고마워요.</p>
          <p className="take-text">
            {device ? "기기를 선생님께 돌려주세요." : "선생님께 다 했다고 알려 주세요."}
          </p>
        </div>
      </TakeFrame>
    )
  }
  if (form === null) {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body">
          <p className="muted">불러오는 중…</p>
        </div>
      </TakeFrame>
    )
  }
  if (step === "intro") {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body">
          <p className="take-question">천천히 읽고, 지금 내 마음에 가장 가까운 것을 골라 주세요.</p>
          {/* 먼저 묻는 질문의 답에 따라 문항 수가 달라져 수를 적지 않는다 */}
          <p className="take-text">
            {form.gate
              ? "한 문항씩 나와요."
              : `모두 ${form.items.length}문항이고, 한 문항씩 나와요.`}
          </p>
          <div className="take-nav">
            <button
              type="button"
              className="take-primary"
              onClick={() => setStep(form.gate ? "gate" : "items")}
            >
              시작할게요
            </button>
          </div>
        </div>
      </TakeFrame>
    )
  }

  if (step === "gate" && form.gate) {
    // 원래 양식의 순서대로 문항보다 먼저 묻는다. 번호가 없고 건너뛸 수 없다
    const gate = form.gate
    const handleGate = async (event: SubmitEvent<HTMLFormElement>) => {
      event.preventDefault()
      if (gateValue === null) {
        return
      }
      setError("")
      setSaving(true)
      try {
        await saveGate(runId, gateValue)
        if (gate.continue_values.includes(gateValue)) {
          setStep("items")
        } else {
          await submitRun(runId)
          setStep("done")
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      } finally {
        setSaving(false)
      }
    }
    return (
      <TakeFrame onExit={openExit}>
        <form className="take-body" onSubmit={handleGate}>
          <fieldset disabled={saving}>
            <legend className="take-question">{gate.text}</legend>
            <div className="take-options">
              {form.options.map((option) => (
                <label
                  key={option.value}
                  className="take-option"
                  data-selected={option.value === gateValue}
                >
                  <input
                    type="radio"
                    name="gate"
                    checked={option.value === gateValue}
                    onChange={() => setGateValue(option.value)}
                  />
                  {option.label}
                </label>
              ))}
            </div>
          </fieldset>
          {error && <p className="form-error">{error}</p>}
          <div className="take-nav">
            <button type="submit" className="take-primary" disabled={gateValue === null || saving}>
              다음
            </button>
          </div>
        </form>
      </TakeFrame>
    )
  }

  const item = form.items[index]
  const draft = drafts[item.no] ?? EMPTY_DRAFT
  const last = index === form.items.length - 1
  // 문항마다 보기가 다른 검사는 그 문항의 보기를 쓴다
  const options = item.options ?? form.options
  // 정해진 보기를 고르면 한 줄을 더 적는 문항. 해당하지 않으면 값이 없거나 null로 온다
  const followup = item.followup ?? null
  const asked =
    followup !== null && draft.value !== null && followup.values.includes(draft.value)
      ? followup.label
      : null

  function keep(next: Draft) {
    setDrafts({ ...drafts, [item.no]: next })
  }

  // 답을 저장하고 다음 문항으로 간다. 마지막 문항이면 제출한다
  async function commit(answer: AnswerIn) {
    setError("")
    setSaving(true)
    try {
      if (device) {
        await takeAnswer(item.no, answer)
      } else {
        await saveAnswer(runId, item.no, answer)
      }
      if (last) {
        if (device) {
          await takeSubmit()
          clearTakeToken() // 이 기기에는 아무것도 남기지 않는다
        } else {
          await submitRun(runId) // 응답은 204뿐이고 점수는 오지 않는다
        }
        setStep("done")
      } else {
        setIndex(index + 1)
      }
    } catch (err) {
      if (device && err instanceof ApiError && err.status === 401) {
        // 답하는 중에 토큰이 끊겼다. 새 코드를 넣으면 저장한 답 다음부터 이어진다
        clearTakeToken()
        setLost({ notice: err.message })
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setSaving(false)
    }
  }

  function handleNext(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft.value !== null) {
      commit({ value: draft.value, note: draft.note })
    }
  }

  // 건너뛴 것도 답처럼 저장한다
  function handleSkip() {
    keep({ ...draft, value: null })
    commit({ skipped: true, note: draft.note })
  }

  // 고른 것은 보내지 않고 화면에 남겨 둔다
  function goPrevious() {
    setError("")
    if (index === 0) {
      setStep("gate") // 첫 문항에서는 먼저 묻는 질문으로 돌아간다
    } else {
      setIndex(index - 1)
    }
  }

  return (
    <TakeFrame
      count={`${index + 1} / ${form.items.length}`}
      progress={(index + 1) / form.items.length}
      onExit={openExit}
    >
      <form className="take-body" onSubmit={handleNext}>
        {form.instruction !== "" && <p className="take-instruction">{form.instruction}</p>}
        {/* 보내는 동안 누른 것이 지금 문항의 답을 바꾸지 않도록 모두 잠근다 */}
        <fieldset disabled={saving}>
          <legend className="take-question">{item.text}</legend>
          <div className="take-options">
            {options.map((option) => (
              <label
                key={option.value}
                className="take-option"
                data-selected={option.value === draft.value}
              >
                <input
                  type="radio"
                  name="answer"
                  checked={option.value === draft.value}
                  onChange={() => keep({ ...draft, value: option.value })}
                />
                {option.label}
              </label>
            ))}
            <button type="button" className="take-skip" onClick={handleSkip}>
              이 문항은 넘어갈게요
            </button>
          </div>
        </fieldset>
        {/* placeholder는 적기 시작하면 사라지므로 질문은 칸 위에 둔다 */}
        {asked !== null && (
          <label className="take-followup" htmlFor="take-note">
            {asked}
          </label>
        )}
        <input
          id="take-note"
          type="text"
          className="take-note"
          aria-label={asked === null ? "이 질문에 덧붙이고 싶은 말" : undefined}
          placeholder={asked !== null ? "안 써도 괜찮아요" : "덧붙이고 싶은 말 (안 써도 괜찮아요)"}
          maxLength={200} // 서버와 같은 한도
          value={draft.note}
          onChange={(e) => keep({ ...draft, note: e.target.value })}
          disabled={saving}
        />
        {error && <p className="form-error">{error}</p>}
        <div className="take-nav">
          {(index > 0 || form.gate) && (
            <button type="button" className="link-button" onClick={goPrevious} disabled={saving}>
              ← 이전 문항
            </button>
          )}
          <button type="submit" className="take-primary" disabled={draft.value === null || saving}>
            {last ? "다 마쳤어요" : "다음"}
          </button>
        </div>
      </form>
    </TakeFrame>
  )
}

// 검사 화면의 공통 틀
function TakeFrame({
  count,
  progress = 0,
  onExit,
  children,
}: {
  count?: string // 예: "4 / 9"
  progress?: number // 0부터 1까지
  onExit?: () => void // 주지 않으면 '종료는 선생님만' 버튼을 숨긴다
  children: ReactNode
}) {
  return (
    <div className="take-page">
      <div className="take-bar">
        <svg
          width="13"
          height="13"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <rect x="4.5" y="9" width="11" height="8" rx="1.5" />
          <path d="M7 9 V6.5 a3 3 0 0 1 6 0 V9" />
        </svg>
        <span>검사 모드</span>
        {onExit && (
          <button type="button" className="take-exit" onClick={onExit}>
            종료는 선생님만 할 수 있어요
          </button>
        )}
      </div>
      <main className="take-card">
        <div className="take-head">
          <h1 className="take-title">마음 체크인</h1>
          {count && <span className="take-hint">정답은 없어요</span>}
          {count && <span className="take-count">{count}</span>}
          {/* 위의 "4 / 9"와 같은 정보라 스크린 리더에는 숨긴다 */}
          <div className="take-progress" aria-hidden="true">
            <div style={{ width: `${progress * 100}%` }} />
          </div>
        </div>
        {children}
        {/* 도움 전화는 응답과 상관없이 항상 보여 준다 */}
        <p className="take-help">
          <span>
            이 검사는 진단이 아니에요. 많이 힘들 땐 <span className="take-phone">109</span>,{" "}
            <span className="take-phone">1388</span>
          </span>
        </p>
      </main>
    </div>
  )
}

// 상담사의 비밀번호를 확인하고 검사 모드를 끝낸다
// 브라우저만으로는 화면을 완전히 잠글 수 없어, 상담사가 옆에 있는 1:1 실시를 전제로 한다
function CounselorExit({
  finished,
  onCancel,
  onUnlocked,
}: {
  finished: boolean // 학생이 제출까지 마쳤는지
  onCancel: () => void
  onUnlocked: () => void
}) {
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [checking, setChecking] = useState(false)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setChecking(true)
    try {
      if (TRIAL) {
        await enterTrial() // 체험판 방문자는 비밀번호를 모르므로 '확인'만 누른다
      } else {
        // 저장된 이메일을 먼저 쓴다. 로그인이 만료되면 getMe는 401이 난다
        const email = getSavedEmail() ?? (await getMe()).email
        await login(email, password)
      }
      endTestMode()
      onUnlocked()
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("비밀번호가 맞지 않습니다.")
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
      setChecking(false)
    }
  }

  return (
    <form className="take-body" onSubmit={handleSubmit}>
      <h2 className="take-question">선생님 확인</h2>
      {!finished && (
        <p className="take-text muted">아직 실시 중입니다. '다음'으로 넘긴 답까지만 남습니다.</p>
      )}
      {TRIAL ? (
        <p className="take-text muted">
          실제로는 여기서 상담사 비밀번호를 넣습니다. 체험판은 '확인'만 누르면 됩니다.
        </p>
      ) : (
        <label className="take-field">
          상담사 비밀번호
          <input
            type="password"
            className="take-password"
            autoComplete="new-password" // 저장된 비밀번호가 채워지면 학생도 통과할 수 있다
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="take-nav">
        <button type="button" className="link-button" onClick={onCancel}>
          ← 검사로 돌아가기
        </button>
        <button type="submit" className="take-primary" disabled={checking}>
          {checking ? "확인 중…" : "확인"}
        </button>
      </div>
    </form>
  )
}

// 화면이 아직 학생 쪽을 향하고 있을 수 있어 결과를 바로 열지 않는다
function TestModeEnded({ runId }: { runId: string }) {
  const navigate = useNavigate()
  // 앞 화면이 결과 화면일 수 있어 뒤로 가기 대신 학생 목록으로 보낸다
  return (
    <div className="take-page">
      <main className="take-card take-ended">
        <h1 className="take-question">검사 모드를 마쳤습니다</h1>
        <p className="take-text">학생이 보고 있지 않을 때 결과를 여세요.</p>
        <div className="take-nav">
          {/* 뒤로 가기로 검사 화면에 돌아오지 않게 한다 */}
          <button
            type="button"
            className="link-button"
            onClick={() => navigate("/students", { replace: true })}
          >
            학생 목록으로
          </button>
          <button
            type="button"
            className="take-primary"
            onClick={() => navigate(`/runs/${runId}`, { replace: true })}
          >
            결과 보기
          </button>
        </div>
      </main>
    </div>
  )
}

// 학생 화면을 그리다 오류가 났을 때의 안내. 새로 불러오면 저장한 답 다음부터 이어진다
// 상담사 PC에서는 검사 모드를 끝낼 수 있도록 종료 버튼을 둔다
export function TakeTrouble({ device = false }: { device?: boolean }) {
  const navigate = useNavigate()
  const [exiting, setExiting] = useState(false)
  if (exiting) {
    return (
      <TakeFrame>
        <CounselorExit
          finished={false}
          onCancel={() => setExiting(false)}
          onUnlocked={() => navigate("/students", { replace: true })}
        />
      </TakeFrame>
    )
  }
  return (
    <TakeFrame onExit={device ? undefined : () => setExiting(true)}>
      <div className="take-body" role="alert">
        <p className="take-question">화면에 문제가 생겼어요.</p>
        <p className="take-text">선생님께 알려 주세요. 다시 열면 하던 곳부터 이어져요.</p>
        <div className="take-nav">
          <button type="button" className="take-primary" onClick={() => window.location.reload()}>
            다시 열기
          </button>
        </div>
      </div>
    </TakeFrame>
  )
}

export default AssessTakePage
