import { useEffect, useState, type ReactNode, type SubmitEvent } from "react"
import { Navigate, useNavigate, useParams } from "react-router"

import { ApiError, clearTakeToken, enterTrial, getMe, getRunForm, getSavedEmail, getTakeToken, login, saveAnswer, saveGate, submitRun, takeAnswer, takeForm, takeStatus, takeSubmit } from "../api"
import { endTestMode, startTestMode } from "../testMode"
import { TRIAL } from "../trial"
import type { AnswerIn, RunForm } from "../types"

// 한 문항에서 학생이 지금 고른 것. 서버에는 '다음'을 누를 때 보낸다 — 고르기만 하고 넘기지 않은 답은 가지 않는다
type Draft = { value: number | null; note: string }

const EMPTY_DRAFT: Draft = { value: null, note: "" }

const TAKE_POLL_MS = 15_000 // 학생 기기가 '이 검사를 아직 해도 되는가'를 묻는 간격 (F23-l)

// 학생 검사 화면(⑦) '마음 체크인' (문답형 말투는 쓰지 않는다, 결정 98. 문항을 그대로 보이고 보기에서 고른다)
// 상담사 틀(AppLayout) 밖이라 메뉴가 없다. 위기 응답에도 화면은 똑같이 넘어간다 — 서버가 점수 · 위기 여부를 보내지 않으므로
// 문항을 받으면 이 탭은 검사 모드(testMode.ts) — 뒤로 가기 · 새로고침을 해도 이 화면으로 돌아와 저장된 답부터 이어서 연다
// 앱 밖으로 나가려 하면 브라우저가 한 번 묻는다(beforeunload)
// device (F6): 학생 기기에서 코드로 연 검사 — 주소는 /take, 요청은 실시 토큰으로(takeForm · takeAnswer · takeSubmit), 검사 모드 잠금 · 선생님 확인은 없다(기기가 다르니까).
// 마치면 토큰을 지우고 '기기를 선생님께 돌려주세요'
function AssessTakePage({ device = false }: { device?: boolean }) {
  const { runId = "" } = useParams() // 주소 /runs/:runId/take의 값 (글자). 학생 기기(/take)에선 비어 있다 — 토큰이 실시를 가리킨다
  const [form, setForm] = useState<RunForm | null>(null) // null = 아직 불러오는 중
  const [loadError, setLoadError] = useState("")
  const [step, setStep] = useState<"intro" | "gate" | "items" | "done">("intro") // 차례: 첫 안내, (먼저 묻는 질문), 문항들, 마침
  // 먼저 묻는 질문 (F23-e): 문항보다 먼저 묻고, '다음'을 누를 때 서버에 저장한다. 이어서 묻는 보기가 아니면 문항을 묻지 않고 제출한다.
  // 그 실시도 기록으로 남는다(요구 사항 2026-11-16). 학생이 보는 마침 화면과 선생님 확인 뒤의 화면은 다른 검사와 같다.
  // 상담사 옆에서만 실시하는 검사에만 있는 질문이라 학생 기기(device)의 길은 없다
  const [gateValue, setGateValue] = useState<number | null>(null)
  const [index, setIndex] = useState(0) // 지금 문항의 순서 (0부터)
  const [drafts, setDrafts] = useState<Record<number, Draft>>({}) // 문항 번호 → 고른 것. 이전 문항으로 돌아가도 남아 있게
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 보내지 않게)
  const [error, setError] = useState("")
  const [exiting, setExiting] = useState(false) // '선생님 확인'(비밀번호) 칸을 열었는가
  const [ended, setEnded] = useState(false) // 비밀번호가 맞아 검사 모드를 끝냈는가
  // 학생 기기의 표시(실시 토큰)가 없거나 더는 통하지 않아 코드를 넣는 화면으로 보내야 하는가 (F23-k). null이면 아니다. notice는 그 화면에 보일 까닭
  // 전에는 "선생님께 새 코드를 받아 주세요"라는 글만 남고 새 코드를 넣을 곳이 없었다(/go를 다시 열어도 남은 표시 때문에 이 화면으로 돌아왔다)
  const [lost, setLost] = useState<{ notice?: string } | null>(null)

  // 처음 그려진 뒤 한 번: 문항(과 이미 저장한 답)을 불러온다
  useEffect(() => {
    async function load() {
      if (device && getTakeToken() === null) {
        setLost({}) // 코드를 넣지 않고 이 주소를 연 기기. 서버에 묻지 않고 코드를 넣는 화면으로 보낸다
        return
      }
      try {
        const loaded = device ? await takeForm() : await getRunForm(runId)
        if (!device) {
          startTestMode(runId) // 이제 이 탭은 검사 모드 — 상담사 화면으로 가려면 비밀번호가 필요하다
        }
        // 이어서 하기: 저장된 답을 화면의 '고른 것'으로 되살리고, 아직 저장하지 않은 첫 문항부터 연다
        const restored: Record<number, Draft> = {}
        for (const saved of loaded.answers) {
          restored[saved.no] = { value: saved.value, note: saved.note ?? "" } // 건너뛴 문항은 value가 null
        }
        setDrafts(restored)
        const savedGate = loaded.gate?.value ?? null // 먼저 묻는 질문에 이미 저장한 답 (F23-e)
        setGateValue(savedGate)
        if (loaded.answers.length > 0) {
          const savedNos = new Set(loaded.answers.map((saved) => saved.no)) // Set : 같은 값이 없는 묶음 — has()로 들어 있는지 빨리 본다
          const firstOpen = loaded.items.findIndex((item) => !savedNos.has(item.no)) // 없으면 -1
          setIndex(firstOpen === -1 ? loaded.items.length - 1 : firstOpen) // 다 저장했는데 제출 전이면 마지막 문항
          setStep("items") // 이미 시작한 검사 — 첫 안내는 건너뛴다
        }
        if (loaded.gate && savedGate !== null) {
          // 먼저 묻는 질문에 답한 검사: 이어서 묻는 답이면 문항부터 연다. 아니면(제출이 끊긴 경우) 그 질문을 다시 보이고 '다음'으로 제출한다
          setStep(loaded.gate.continue_values.includes(savedGate) ? "items" : "gate")
        }
        setForm(loaded)
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setStep("done") // 이미 제출한 검사 (마친 뒤 새로고침 등) — 마친 화면을 그대로 보여 준다
        } else if (device && err instanceof ApiError && err.status === 401) {
          // 표시가 통하지 않는다(코드를 다시 만들었거나 시간이 지났다). 이 탭의 표시를 지우고 코드를 넣는 화면으로 보낸다 (F23-k)
          clearTakeToken()
          setLost({ notice: err.message })
        } else {
          setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        }
      }
    }
    load()
  }, [runId, device])

  // 검사 중에 이 페이지를 떠나려 하면(뒤로 가기로 앱 밖까지 · 창 닫기 · 새로고침) 브라우저가 한 번 묻는다
  // 앱 안의 이동은 문지기가 검사 화면으로 돌려보내지만, 앱 밖으로 나가는 것은 브라우저가 정하는 일이라 '묻기'까지만 할 수 있다
  const answering = form !== null && step !== "done" && !ended // 다 마쳤거나 선생님이 끝낸 뒤에는 묻지 않는다
  useEffect(() => {
    if (!answering) {
      return
    }
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault() // "사이트에서 나가시겠습니까?" 창을 띄운다 — 문구는 브라우저가 정한다
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn) // 화면을 떠나거나 다 마치면 떼어 낸다
  }, [answering])

  // 학생 기기 (F23-l, 결정 134): 이 검사를 아직 해도 되는지 15초마다, 그리고 가려졌던 탭이 다시 보일 때 서버에 묻는다.
  // 상담사가 학급 세션을 닫았거나 코드를 다시 만들었으면(401) 학생이 아무것도 누르지 않아도 이 화면을 닫고 코드를 넣는 화면으로 보낸다.
  // 서버가 거절하는 것만으로는 모자라다: 화면에 떠 있는 문항과 '이전 문항'으로 보이는 답은 이 탭에 그대로 남아,
  // 검사 화면을 띄워 둔 채 떠난 학생의 답을 다음 학생이 넘겨 볼 수 있다. 화면이 닫히면 그 답도 이 탭에서 사라진다.
  // 연결이 끊겨 묻지 못한 것은 넘어간다(다음에 다시 묻는다)
  const watching = device && form !== null && step !== "done" && lost === null
  useEffect(() => {
    if (!watching) {
      return
    }
    let stale = false // 이 화면을 떠난 뒤에 도착한 응답은 버린다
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

  const openExit = device ? undefined : () => setExiting(true) // 학생 기기엔 '종료는 선생님만'이 없다 — 상담사 PC가 따로 있다

  if (lost !== null) {
    // Navigate : 그려지는 순간 그 주소로 옮긴다. state는 옮겨 간 화면이 useLocation().state로 받는다. replace라서 '뒤로'로 이 화면에 돌아오지 않는다
    return <Navigate to="/go" replace state={lost} />
  }
  if (ended) {
    return <TestModeEnded runId={runId} />
  }
  if (exiting) {
    return (
      <TakeFrame>
        <CounselorExit finished={step === "done"} onCancel={() => setExiting(false)} onUnlocked={() => setEnded(true)} />
      </TakeFrame>
    )
  }
  if (loadError) {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body"><p className="form-error">{loadError}</p></div>
      </TakeFrame>
    )
  }
  if (step === "done") {
    // 마침: 점수도 결과도 보여 주지 않는다 — 결과는 상담사가 보고 직접 이야기한다
    return (
      <TakeFrame progress={1} onExit={openExit}>
        <div className="take-body">
          <p className="take-question">다 마쳤어요. 끝까지 해 줘서 고마워요.</p>
          <p className="take-text">{device ? "기기를 선생님께 돌려주세요." : "선생님께 다 했다고 알려 주세요."}</p>
        </div>
      </TakeFrame>
    )
  }
  if (form === null) {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body"><p className="muted">불러오는 중…</p></div>
      </TakeFrame>
    )
  }
  if (step === "intro") {
    return (
      <TakeFrame onExit={openExit}>
        <div className="take-body">
          <p className="take-question">천천히 읽고, 지금 내 마음에 가장 가까운 것을 골라 주세요.</p>
          {/* 먼저 묻는 질문이 있는 검사는 그 답에 따라 문항 수가 달라져서 수를 말하지 않는다 */}
          <p className="take-text">{form.gate ? "한 문항씩 나와요." : `모두 ${form.items.length}문항이고, 한 문항씩 나와요.`}</p>
          <div className="take-nav">
            <button type="button" className="take-primary" onClick={() => setStep(form.gate ? "gate" : "items")}>시작할게요</button>
          </div>
        </div>
      </TakeFrame>
    )
  }

  if (step === "gate" && form.gate) {
    // 먼저 묻는 질문: 원판 양식의 차례대로 문항보다 먼저 묻는다. 번호가 없고 건너뛸 수 없다. '다음'을 누르면 답을 저장한다.
    // 이어서 묻는 보기가 아니면 문항을 묻지 않고 제출한다. 학생이 보는 마침 화면은 어느 쪽이든 같다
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
                <label key={option.value} className="take-option" data-selected={option.value === gateValue}>
                  <input type="radio" name="gate" checked={option.value === gateValue} onChange={() => setGateValue(option.value)} />
                  {option.label}
                </label>
              ))}
            </div>
          </fieldset>
          {error && <p className="form-error">{error}</p>}
          <div className="take-nav">
            <button type="submit" className="take-primary" disabled={gateValue === null || saving}>다음</button>
          </div>
        </form>
      </TakeFrame>
    )
  }

  // ── 여기부터는 문항을 푸는 중 (위에서 return하지 않았으면 form이 있고 step은 "items") ──
  const item = form.items[index]
  const draft = drafts[item.no] ?? EMPTY_DRAFT // 처음 보는 문항이면 빈 것
  const last = index === form.items.length - 1
  // 문항마다 보기가 다른 검사 (F23-e): 그 문항의 보기를 그린다. 없으면 공통 보기
  const options = item.options ?? form.options
  // 덧붙여 적는 말의 물음 (F23-e): 그 문항에서 정해진 보기를 고르면 한 줄 칸 위에 그 물음이 보인다. 적지 않아도 넘어간다
  // 물음이 없는 문항은 그 칸이 오지 않거나 null로 온다. 둘 다 없는 것으로 읽는다 (F23-h: null을 있는 것으로 읽어, 학생 기기에서 보기를 고르면 화면이 비었다)
  const followup = item.followup ?? null
  const asked = followup !== null && draft.value !== null && followup.values.includes(draft.value) ? followup.label : null

  // 이 문항에서 고른 것을 바꿔 넣는다 — 화면에만. 서버에는 '다음'을 누를 때
  function keep(next: Draft) {
    setDrafts({ ...drafts, [item.no]: next })
  }

  // 이 문항을 서버에 저장하고 다음 문항으로. 마지막 문항이면 제출까지 한다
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
          clearTakeToken() // 이 기기에 남는 것은 없다
        } else {
          await submitRun(runId) // 돌아오는 것은 '받았음'(204)뿐 — 점수 · 위기 여부는 오지 않는다
        }
        setStep("done")
      } else {
        setIndex(index + 1)
      }
    } catch (err) {
      if (device && err instanceof ApiError && err.status === 401) {
        // 답하는 도중에 표시가 끊겼다. 불러올 때와 같이 코드를 넣는 화면으로 보낸다. 새 코드를 넣으면 '다음'으로 넘긴 답 다음부터 이어진다 (F23-k)
        clearTakeToken()
        setLost({ notice: err.message })
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setSaving(false)
    }
  }

  // '다음': 고른 보기와 한 줄을 같이 보낸다
  function handleNext(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft.value !== null) {
      commit({ value: draft.value, note: draft.note })
    }
  }

  // '이 문항은 넘어갈게요': 건너뜀도 답처럼 저장한다 (2-4 ②-b). 골라 둔 보기가 있었으면 지운다
  function handleSkip() {
    keep({ ...draft, value: null })
    commit({ skipped: true, note: draft.note })
  }

  // '이전 문항': 돌아가기만 — 지금 문항에서 고른 것은 보내지 않고 화면에 남겨 둔다
  function goPrevious() {
    setError("")
    if (index === 0) {
      setStep("gate") // 첫 문항에서는 먼저 묻는 질문으로 돌아간다 (F23-e). 거기서 고른 답이 그대로 보인다
    } else {
      setIndex(index - 1)
    }
  }

  return (
    <TakeFrame count={`${index + 1} / ${form.items.length}`} progress={(index + 1) / form.items.length} onExit={openExit}>
      <form className="take-body" onSubmit={handleNext}>
        {form.instruction !== "" && <p className="take-instruction">{form.instruction}</p>}  {/* 안내문이 없는 검사(F23-e)는 문항만 보인다 */}
        {/* fieldset + legend : 보기 묶음에 문항 글을 이름으로 붙인다 — 화면 낭독기가 문항을 읽은 뒤 보기를 읽는다
            disabled : 보내는 동안은 안의 보기 · 넘어가기를 모두 잠근다. 다음 문항을 고른다고 누른 것이 아직 화면에 있는 이 문항의 답을 바꾸지 않게 */}
        <fieldset disabled={saving}>
          <legend className="take-question">{item.text}</legend>
          <div className="take-options">
            {options.map((option) => (
              <label key={option.value} className="take-option" data-selected={option.value === draft.value}>
                <input
                  type="radio"
                  name="answer"
                  checked={option.value === draft.value}
                  onChange={() => keep({ ...draft, value: option.value })} // 고르기만 — 저절로 넘어가지 않는다
                />
                {option.label}
              </label>
            ))}
            <button type="button" className="take-skip" onClick={handleSkip}>이 문항은 넘어갈게요</button>
          </div>
        </fieldset>
        {/* 물음은 칸 위에 글로 둔다: 칸 안의 흐린 글(placeholder)은 적기 시작하면 사라져 무엇을 물었는지 남지 않는다(GOV.UK Design System의 text input 지침) */}
        {asked !== null && <label className="take-followup" htmlFor="take-note">{asked}</label>}
        <input
          id="take-note"
          type="text"
          className="take-note"
          aria-label={asked === null ? "이 질문에 덧붙이고 싶은 말" : undefined}
          placeholder={asked !== null ? "안 써도 괜찮아요" : "덧붙이고 싶은 말 (안 써도 괜찮아요)"}
          maxLength={200} // 서버와 같은 한도
          value={draft.note}
          onChange={(e) => keep({ ...draft, note: e.target.value })}
          disabled={saving} // 보기와 같은 이유로 보내는 동안 잠근다
        />
        {error && <p className="form-error">{error}</p>}
        <div className="take-nav">
          {(index > 0 || form.gate) && (
            <button type="button" className="link-button" onClick={goPrevious} disabled={saving}>← 이전 문항</button>
          )}
          <button type="submit" className="take-primary" disabled={draft.value === null || saving}>
            {last ? "다 마쳤어요" : "다음"}
          </button>
        </div>
      </form>
    </TakeFrame>
  )
}

// 검사 모드의 틀 — 어느 단계에서든 같다: 맨 위 '검사 모드' 띠, 카드 머리(마음 체크인 · 진행 막대), 맨 아래 도움 전화
function TakeFrame({ count, progress = 0, onExit, children }: {
  count?: string // 예: "4 / 9" — 문항을 푸는 동안만
  progress?: number // 진행 막대 0 ~ 1
  onExit?: () => void // '종료는 선생님만' 단추를 눌렀을 때. 안 주면 단추를 숨긴다 (비밀번호 칸이 열린 동안)
  children: ReactNode
}) {
  return (
    <div className="take-page">
      <div className="take-bar">
        <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="4.5" y="9" width="11" height="8" rx="1.5" />
          <path d="M7 9 V6.5 a3 3 0 0 1 6 0 V9" />
        </svg>
        <span>검사 모드</span>
        {onExit && <button type="button" className="take-exit" onClick={onExit}>종료는 선생님만 할 수 있어요</button>}
      </div>
      <main className="take-card">
        <div className="take-head">
          <h1 className="take-title">마음 체크인</h1>
          {count && <span className="take-hint">정답은 없어요</span>}
          {count && <span className="take-count">{count}</span>}
          {/* 진행 막대: "4 / 9"와 같은 정보라 화면 낭독기에는 숨긴다 */}
          <div className="take-progress" aria-hidden="true">
            <div style={{ width: `${progress * 100}%` }} />
          </div>
        </div>
        {children}
        {/* 도움 전화는 조건 없이 늘 보인다
            자살예방 상담전화는 2024년 1월부터 109로 통합(옛 1393), 청소년 상담은 1388 — 둘 다 24시간 */}
        <p className="take-help">
          <span>
            이 검사는 진단이 아니에요. 많이 힘들 땐 <span className="take-phone">109</span>, <span className="take-phone">1388</span>
          </span>
        </p>
      </main>
    </div>
  )
}

// '종료는 선생님만': 지금 로그인한 상담사의 비밀번호를 다시 확인한다 — 확인은 로그인 주소로 (이메일은 저장해 둔 것, 없으면 서버에 묻는다)
// 브라우저로는 완벽한 잠금이 안 된다. 상담사가 옆에 있는 1:1 실시를 전제로 한 확인 단계다
function CounselorExit({ finished, onCancel, onUnlocked }: {
  finished: boolean // 학생이 제출까지 마쳤는가
  onCancel: () => void
  onUnlocked: () => void // 비밀번호가 맞았을 때 — 부모가 '검사 모드를 마쳤습니다'로 바꾼다
}) {
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [checking, setChecking] = useState(false) // 확인 중이면 버튼을 잠근다

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setChecking(true)
    try {
      if (TRIAL) {
        await enterTrial() // 체험판 (trial.ts): 방문자는 비밀번호를 모르므로 '확인'만 누른다
      } else {
        // 이메일은 묻지 않는다 — 지금 로그인한 상담사의 것. 저장된 것을 쓰면 로그인이 만료된 뒤에도 확인이 된다 (getMe는 401이 나므로)
        const email = getSavedEmail() ?? (await getMe()).email
        await login(email, password) // 맞으면 새 토큰을 받아 넣고, 틀리면 401
      }
      endTestMode() // 이 탭의 검사 모드 표시를 지운다 — 이제 문지기가 상담사 화면을 막지 않는다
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
      {!finished && <p className="take-text muted">아직 실시 중입니다. '다음'으로 넘긴 답까지만 남습니다.</p>}
      {TRIAL ? <p className="take-text muted">실제로는 여기서 상담사 비밀번호를 넣습니다. 체험판은 '확인'만 누르면 됩니다.</p> : <label className="take-field">
        상담사 비밀번호
        <input
          type="password"
          className="take-password"
          autoComplete="new-password" // 브라우저에 저장된 비밀번호를 채워 주지 않게 — 학생이 눌러서 채우면 확인이 의미 없다
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>}
      {error && <p className="form-error">{error}</p>}
      <div className="take-nav">
        <button type="button" className="link-button" onClick={onCancel}>← 검사로 돌아가기</button>
        <button type="submit" className="take-primary" disabled={checking}>{checking ? "확인 중…" : "확인"}</button>
      </div>
    </form>
  )
}

// 비밀번호가 맞은 뒤: 결과를 바로 띄우지 않고 한 번 멈춘다 — 이 화면이 아직 학생 쪽(보조 모니터 · 태블릿)을 향하고 있을 수 있어서.
// 결과에는 점수와 위기 알림이 나온다. 학생이 보지 않는 곳에서 상담사가 직접 연다
function TestModeEnded({ runId }: { runId: string }) {
  const navigate = useNavigate()
  // 이 화면만은 '뒤로'(navigate(-1))에 기대지 않는다 — 검사 중 학생이 누른 뒤로 가기를 문지기가 검사 주소로 바꿔 놓았을 수 있고,
  // 앞 항목이 결과 화면(점수 · 위기 알림)일 수도 있다. 학생 목록이라는 고정된 곳으로 (4-2-d 검토)
  return (
    <div className="take-page">
      <main className="take-card take-ended">
        <h1 className="take-question">검사 모드를 마쳤습니다</h1>
        <p className="take-text">학생이 보고 있지 않을 때 결과를 여세요.</p>
        <div className="take-nav">
          {/* replace : 검사 화면을 방문 기록에서 지운다 — 뒤로 가기로 다시 들어오지 않게 */}
          <button type="button" className="link-button" onClick={() => navigate("/students", { replace: true })}>학생 목록으로</button>
          <button type="button" className="take-primary" onClick={() => navigate(`/runs/${runId}`, { replace: true })}>
            결과 보기
          </button>
        </div>
      </main>
    </div>
  )
}

// 학생이 보는 화면(검사 화면, 코드를 넣는 화면)을 그리다 오류가 났을 때 그 화면 대신 보이는 안내 (F23-j). App.tsx의 오류 경계가 쓴다.
// 화면이 통째로 비는 대신 학생이 할 일을 알린다. '다시 열기'로 새로 불러오면 '다음'으로 넘긴 답 다음부터 이어진다.
// 상담사 PC의 화면 실시(device가 아님)에서는 '종료는 선생님만'을 그대로 둔다. 이 탭은 검사 모드라서, 그 길이 없으면 상담사 화면으로 돌아갈 수 없다
export function TakeTrouble({ device = false }: { device?: boolean }) {
  const navigate = useNavigate()
  const [exiting, setExiting] = useState(false) // '선생님 확인'(비밀번호) 칸을 열었는가
  if (exiting) {
    return (
      <TakeFrame>
        <CounselorExit finished={false} onCancel={() => setExiting(false)} onUnlocked={() => navigate("/students", { replace: true })} />
      </TakeFrame>
    )
  }
  return (
    <TakeFrame onExit={device ? undefined : () => setExiting(true)}>
      <div className="take-body" role="alert">
        <p className="take-question">화면에 문제가 생겼어요.</p>
        <p className="take-text">선생님께 알려 주세요. 다시 열면 하던 곳부터 이어져요.</p>
        <div className="take-nav">
          <button type="button" className="take-primary" onClick={() => window.location.reload()}>다시 열기</button>
        </div>
      </div>
    </TakeFrame>
  )
}

export default AssessTakePage
