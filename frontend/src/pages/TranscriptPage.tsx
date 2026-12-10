import { useEffect, useRef, useState } from "react"
import { Link, useNavigate, useParams } from "react-router"

import { ApiError, confirmTranscript, createTypedTranscript, deleteTranscript, deleteTranscriptAudio, fetchTranscriptAudio, getTranscriptPage, retryTranscript, saveTranscript, summarizeTranscript, updateNote, uploadTranscriptAudio } from "../api"
import { CASE, STUDENT, useGoBack } from "../back"
import { useDraft } from "../draft"
import StudentLabel from "../components/StudentLabel"
import { dateText, timeText, todayISO } from "../format"
import { NOTE_HEAD_LABEL, SPEAKER_LABEL, TRANSCRIPT_STATUS_LABEL } from "../labels"
import type { AiSummaryOut, Segment, Speaker, TranscriptOut, TranscriptPage as PageData } from "../types"

// 축어록 (F12, 결정 23 — 시안 ⑬): 회기(상담일지) 하나에 축어록 하나. 순서는 보호자 녹음 동의가 있어야 올림 → 이 PC 안에서 글로(서버가 뒤에서, 3초마다 진행률)
// → 원본은 암호문으로 두고 검수('확인 필요' 구간은 들어 보고 확인함) → 확정하면 음성 삭제. 직접 입력(줄마다 발화)도 같은 화면. 화면은 상태에 따라 칸 하나만 보인다:
// 없음(올리기 · 직접 입력) / 변환 중(진행률) / 실패(까닭 · 다시) / 검수 · 확정(발화 목록). 학생 이름은 머리에만(발화엔 '상담사 · 학생'). 확정한 뒤엔 'AI 요약'(F13) — 검토해 상담일지에 덧붙인다
const POLL_MS = 3000
const SPEAKERS: Speaker[] = ["counselor", "student", "other"]
const ACCEPT = ".m4a,.mp3,.wav,.webm,.ogg,.oga,.aac,.flac,.wma,.amr"

function clock(seconds: number | null): string {
  if (seconds === null) return ""
  const whole = Math.floor(seconds)
  const minutes = Math.floor(whole / 60)
  return `${minutes}:${String(whole % 60).padStart(2, "0")}`
}

function lengthText(seconds: number | null): string {
  if (seconds === null) return ""
  const minutes = Math.floor(seconds / 60)
  return minutes ? `${minutes}분 ${seconds % 60}초` : `${seconds}초`
}

function stamp(iso: string | null): string {
  return iso ? `${dateText(iso, todayISO())} ${timeText(iso)}` : ""
}

const TRANSCRIPT_PARENTS = [CASE, STUDENT]   // 돌아가기가 갈 수 있는 앞 화면: 축어록은 케이스나 학생 화면의 일지 줄에서 연다 (F25-a)

function TranscriptPage() {
  const { noteId } = useParams()
  const navigate = useNavigate()
  const [page, setPage] = useState<PageData | null>(null)
  const [rows, setRows] = useState<Segment[]>([])   // 검수 중인 발화 — 저장 전까지 화면에만
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState("")
  const [typed, setTyped] = useState(false)   // 직접 입력 칸을 열었는가
  const [typedText, setTypedText] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement>(null)
  const [summary, setSummary] = useState<AiSummaryOut | null>(null)   // AI 요약 (F13, 결정 83) — 화면에만. 검토해 고친 글을 상담일지에 덧붙일 때 저장된다
  const [summaryText, setSummaryText] = useState("")
  const [summarizing, setSummarizing] = useState(false)
  useDraft(dirty || (typed && typedText.trim() !== ""))

  const transcript = page?.transcript ?? null
  const status = transcript?.status ?? null
  const working = status === "queued" || status === "running"
  // 이 축어록이 달린 일지가 있는 화면: 케이스가 있으면 케이스, 없으면 학생 화면. 돌아가기의 기본 자리이고 '학생 정보' 링크가 가는 곳이다
  const back = page === null ? "/students" : page.note.case_id !== null ? `/cases/${page.note.case_id}` : `/students/${page.student.id}`
  const goBack = useGoBack(TRANSCRIPT_PARENTS, back)   // 다른 화면과 같은 '돌아가기' (F25-a). 전에는 위쪽의 작은 학생 이름 링크가 돌아가는 유일한 길이었다

  function take(data: PageData) {
    setPage(data)
    if (data.transcript !== null && (data.transcript.status === "done" || data.transcript.status === "confirmed")) {
      setRows(data.transcript.segments)
      setDirty(false)
    }
  }

  function takeTranscript(one: TranscriptOut) {
    if (page !== null) {
      take({ ...page, transcript: one })
    }
  }

  function fail(err: unknown) {
    setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
  }

  useEffect(() => {
    if (noteId === undefined) return
    let stale = false
    getTranscriptPage(noteId).then((data) => { if (!stale) take(data) }).catch((err) => { if (!stale) fail(err) })
    return () => { stale = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [noteId])

  // 변환 중이면 3초마다 다시 — 서버가 진행률을 5%마다 적는다
  useEffect(() => {
    if (!working || noteId === undefined) return
    const timer = window.setTimeout(() => {
      getTranscriptPage(noteId).then(take).catch(fail)
    }, POLL_MS)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [working, transcript?.progress, transcript?.status, noteId])

  // 음성 주소(blob)는 화면을 떠날 때 거둔다
  useEffect(() => () => { if (audioUrl) URL.revokeObjectURL(audioUrl) }, [audioUrl])

  async function run(job: () => Promise<void>, done = "") {
    if (busy) return
    setBusy(true)
    setError("")
    setSaved("")
    try {
      await job()
      setSaved(done)
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  function upload() {
    if (noteId === undefined || file === null) return
    run(async () => { takeTranscript(await uploadTranscriptAudio(noteId, file)); setFile(null) })
  }

  function submitTyped() {
    if (noteId === undefined) return
    run(async () => { takeTranscript(await createTypedTranscript(noteId, typedText)); setTyped(false); setTypedText("") }, "축어록을 만들었습니다. 발화자를 붙이고 확정하세요.")
  }

  function change(index: number, patch: Partial<Segment>) {
    setRows(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)))
    setDirty(true)
    setSaved("")
  }

  function save() {
    if (transcript === null) return
    run(async () => { takeTranscript(await saveTranscript(transcript.id, rows.map(({ text, speaker, done }) => ({ text, speaker, done })))) }, "저장했습니다.")
  }

  function confirm() {
    if (transcript === null) return
    const left = rows.filter((row) => row.flag && !row.done).length
    if (left > 0) {
      setError(`확인 필요 ${left}곳이 남았습니다. 각 구간을 들어 보고 '확인함'에 표시해 주세요.`)
      return
    }
    if (!window.confirm("검수 완료로 표시하면 원본 음성이 삭제되어 복원할 수 없습니다. 계속할까요?")) return
    run(async () => {
      if (dirty) await saveTranscript(transcript.id, rows.map(({ text, speaker, done }) => ({ text, speaker, done })))
      takeTranscript(await confirmTranscript(transcript.id))
      if (audioUrl) { URL.revokeObjectURL(audioUrl); setAudioUrl(null) }
    }, "확정했습니다. 원본 음성은 삭제했습니다.")
  }

  function dropAudio() {
    if (transcript === null || !window.confirm("원본 음성을 지금 삭제할까요? 삭제하면 구간을 다시 들을 수 없습니다.")) return
    run(async () => {
      await deleteTranscriptAudio(transcript.id)
      if (audioUrl) { URL.revokeObjectURL(audioUrl); setAudioUrl(null) }
      if (noteId !== undefined) take(await getTranscriptPage(noteId))
    }, "원본 음성을 삭제했습니다.")
  }

  function remove() {
    if (transcript === null || !window.confirm("이 축어록을 삭제할까요? 업로드한 음성도 함께 삭제됩니다.")) return
    run(async () => {
      await deleteTranscript(transcript.id)
      setDirty(false)
      if (noteId !== undefined) take(await getTranscriptPage(noteId))
    }, "축어록을 삭제했습니다.")
  }

  function retry() {
    if (transcript === null) return
    run(async () => { takeTranscript(await retryTranscript(transcript.id)) })
  }

  // AI 요약 (F13): 확정한 축어록만, 이 PC의 모델이 쓴다. 이름은 서버가 가려 보낸다
  function summarize() {
    if (transcript === null) return
    setSummarizing(true)
    run(async () => { const out = await summarizeTranscript(transcript.id); setSummary(out); setSummaryText(out.summary) }).finally(() => setSummarizing(false))
  }

  // 검토한 요약을 상담일지 상세 일지 뒤에 덧붙인다 — 이때 비로소 저장된다
  function appendSummary() {
    if (page === null || summaryText.trim() === "") return
    run(async () => {
      const saved = await updateNote(page.note.id, { content: `${page.note.content.trimEnd()}\n\n[축어록 요약]\n${summaryText.trim()}` })
      setPage({ ...page, note: { ...page.note, content: saved.content } })
      setSummary(null)
    }, "상담일지에 덧붙였습니다.")
  }

  // 음성은 처음 들을 때 한 번 받는다(서버가 play_audio를 기록). <audio>가 그려진 뒤 구간으로 옮겨 재생. 듣는 동안에도 고치기 · 저장은 그대로(busy를 쓰지 않는다)
  async function listen(start: number | null) {
    if (transcript === null) return
    try {
      if (audioUrl === null) {
        setError("")
        setAudioUrl(await fetchTranscriptAudio(transcript.id))
        await new Promise((resolve) => window.setTimeout(resolve, 150))   // <audio>가 그려질 틈
      }
      const element = audioRef.current
      if (element !== null && start !== null) {
        element.currentTime = start
        element.play().catch(() => undefined)   // 기다리지 않는다(소리 장치가 없으면 끝나지 않는 약속) — 자동 재생을 막는 브라우저면 조용히, 조작 막대는 떠 있다
      }
    } catch (err) {
      fail(err)
    }
  }

  if (page === null) {
    return (
      <section className="transcript-page">
        <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
        {error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>}
      </section>
    )
  }

  const title = page.session !== null ? `${page.session}회기 축어록` : `${NOTE_HEAD_LABEL[page.note.kind]} 축어록`
  const left = rows.filter((row) => row.flag && !row.done).length

  return (
    <section className="transcript-page">
      {/* '돌아가기'는 제목 줄 위에: 케이스, 결과, 학생 등록 화면과 같은 자리와 같은 모양 (F25-a) */}
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      <p className="transcript-head">
        <Link to={back}><StudentLabel student={page.student} /></Link> {dateText(page.note.held_at, todayISO())} {timeText(page.note.held_at)}
      </p>
      <h2>{title}</h2>

      {transcript === null && (
        <>
          <fieldset className="registry-block transcript-new">
            <legend>녹음 파일에서 만들기</legend>
            {page.recording_consent_at === null ? (
              <p className="registry-rule transcript-consent" data-ok="false">보호자의 녹음 동의가 아직 없습니다. <Link to={back}>학생 정보</Link>에서 녹음 동의일을 적은 뒤 업로드할 수 있습니다.</p>
            ) : (
              <p className="registry-rule transcript-consent" data-ok="true">보호자 녹음 동의 {dateText(page.recording_consent_at, todayISO())}. 변환은 이 PC 안에서만 하고, 확정하면 원본 음성은 삭제합니다.</p>
            )}
            {!page.engine.available && <p className="form-error transcript-engine">{page.engine.reason}</p>}
            <div className="transcript-upload">
              <input type="file" accept={ACCEPT} aria-label="녹음 파일" disabled={page.recording_consent_at === null || !page.engine.available || busy}
                     onClick={(e) => { e.currentTarget.value = "" }} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <button type="button" className="fill-button" disabled={file === null || busy} onClick={upload}>업로드</button>
              <span className="muted">m4a, mp3, wav 파일. 40분 녹음은 변환에 15분쯤 걸립니다. 다른 화면으로 가도 변환은 이어집니다.</span>
            </div>
          </fieldset>
          <fieldset className="registry-block transcript-typed">
            <legend>직접 입력</legend>
            {!typed ? (
              <button type="button" className="line-button" onClick={() => setTyped(true)}>글로 적기</button>
            ) : (
              <>
                <textarea rows={8} value={typedText} maxLength={200000} placeholder={"줄마다 발화 하나. 앞에 '상담사:'나 '학생:'을 붙이면 발화자가 됩니다.\n상담사: 지난주에 잠은 좀 어땠어?\n학생: 그냥 새벽에 자주 깨요."} onChange={(e) => setTypedText(e.target.value)} />
                <div className="transcript-actions">
                  <button type="button" className="fill-button" disabled={typedText.trim() === "" || busy} onClick={submitTyped}>저장</button>
                  <button type="button" className="line-button" disabled={busy} onClick={() => { setTyped(false); setTypedText("") }}>취소</button>
                </div>
              </>
            )}
          </fieldset>
        </>
      )}

      {transcript !== null && working && (
        <fieldset className="registry-block transcript-working">
          <legend>{TRANSCRIPT_STATUS_LABEL[transcript.status]}</legend>
          <p>{transcript.status === "queued" ? "차례를 기다리는 중입니다." : `글로 옮기는 중입니다. ${transcript.progress}%`}</p>
          <progress className="transcript-progress" value={transcript.progress} max={100} aria-label="변환 진행률" />
          <ul className="transcript-meta">
            <li>파일 {transcript.file_name}</li>
            <li>이 PC 안에서 변환합니다. 끝나면 여기에 발화가 나옵니다</li>
          </ul>
        </fieldset>
      )}

      {transcript !== null && transcript.status === "failed" && (
        <fieldset className="registry-block transcript-failed">
          <legend>변환 실패</legend>
          <p className="form-error">{transcript.error}</p>
          <div className="transcript-actions">
            {transcript.audio_available && <button type="button" className="fill-button" disabled={busy} onClick={retry}>다시 시도</button>}
            <button type="button" className="line-button" disabled={busy} onClick={remove}>축어록 삭제</button>
          </div>
        </fieldset>
      )}

      {transcript !== null && (transcript.status === "done" || transcript.status === "confirmed") && (
        <>
          <ul className="transcript-meta">
            {transcript.source === "audio" ? <li>녹음 파일 {transcript.file_name}{transcript.audio_seconds !== null && ` (${lengthText(transcript.audio_seconds)})`}</li> : <li>직접 입력</li>}
            {page.recording_consent_at !== null && <li>보호자 녹음 동의 {dateText(page.recording_consent_at, todayISO())}</li>}
            {transcript.transcribed_at && <li>변환 {stamp(transcript.transcribed_at)}{transcript.model_name && ` (${transcript.model_name})`}</li>}
            {transcript.source === "audio" && (transcript.audio_available ? <li>원본 음성 보관 중 (확정하면 삭제)</li> : <li>원본 음성 삭제됨{transcript.audio_deleted_at && ` (${stamp(transcript.audio_deleted_at)})`}</li>)}
            {transcript.confirmed_at && <li className="transcript-confirmed">확정 {stamp(transcript.confirmed_at)}</li>}
          </ul>
          <div className="transcript-tools">
            {transcript.status === "done" && <span className="transcript-left" data-left={left}>{left > 0 ? `확인 필요 ${left}곳 남음` : "확인 필요 없음"}</span>}
            {transcript.audio_available && audioUrl === null && <button type="button" className="line-button" disabled={busy} onClick={() => listen(null)}>음성 듣기</button>}
            {audioUrl !== null && <audio ref={audioRef} controls src={audioUrl} aria-label="원본 음성" />}
            {transcript.status === "confirmed" && <button type="button" className="line-button transcript-ai-button" disabled={busy} onClick={summarize}>{summarizing ? "AI가 쓰는 중… (긴 축어록은 몇 분)" : "AI 요약"}</button>}
          </div>
          {summary !== null && (
            <fieldset className="registry-block transcript-ai">
              <legend>AI 요약</legend>
              <p className="ai-sources">근거: {summary.sources.join(", ")} ({summary.model}, {summary.seconds}초)</p>
              {summary.warnings.map((line) => <p key={line} className="form-error">{line}</p>)}
              <textarea aria-label="AI 요약" value={summaryText} rows={8} maxLength={4000} onChange={(e) => setSummaryText(e.target.value)} />
              <div className="transcript-actions">
                <button type="button" className="fill-button" disabled={busy || summaryText.trim() === ""} onClick={appendSummary}>상담일지에 덧붙이기</button>
                <button type="button" className="line-button" disabled={busy} onClick={() => setSummary(null)}>닫기</button>
                <span className="muted">검토해 수정한 뒤 덧붙이세요</span>
              </div>
            </fieldset>
          )}
          <ol className="utterance-list">
            {rows.map((row, index) => (
              <li key={row.no} className="utterance" data-flag={row.flag || undefined} data-speaker={row.speaker ?? undefined}>
                <div className="utterance-side">
                  <select aria-label={`${row.no}번 발화자`} value={row.speaker ?? ""} onChange={(e) => change(index, { speaker: (e.target.value || null) as Speaker | null })}>
                    <option value="">발화자</option>
                    {SPEAKERS.map((key) => <option key={key} value={key}>{SPEAKER_LABEL[key]}</option>)}
                  </select>
                  <span>{row.no}{row.start !== null && ` (${clock(row.start)})`}</span>
                  {transcript.audio_available && row.start !== null && <button type="button" className="link-button" disabled={busy} onClick={() => listen(row.start)}>듣기</button>}
                </div>
                <div>
                  <textarea aria-label={`${row.no}번 발화`} value={row.text} maxLength={2000} rows={Math.max(1, Math.ceil(row.text.length / 60))} onChange={(e) => change(index, { text: e.target.value })} />
                  {row.flag && (
                    <label className="utterance-check" data-done={row.done}>
                      <input type="checkbox" checked={row.done} onChange={(e) => change(index, { done: e.target.checked })} /> {row.done ? "확인함" : "확인 필요: 음성이 불분명한 구간입니다. 들어 보고 수정한 뒤 표시하세요"}
                    </label>
                  )}
                </div>
              </li>
            ))}
          </ol>
          <div className="transcript-actions">
            <button type="button" className={transcript.status === "done" ? "line-button" : "fill-button"} disabled={!dirty || busy} onClick={save}>저장</button>
            {transcript.status === "done" && <button type="button" className="fill-button" disabled={busy} onClick={confirm}>검수 완료로 표시</button>}
            {transcript.status === "done" && transcript.audio_available && <button type="button" className="line-button" disabled={busy} onClick={dropAudio}>원본 음성 지금 삭제</button>}
            {transcript.status === "done" && <button type="button" className="link-button" disabled={busy} onClick={remove}>축어록 삭제</button>}
            <span className="muted" role="status">{saved}</span>
          </div>
        </>
      )}

      {error && transcript !== null && <p className="form-error">{error}</p>}
      {error && transcript === null && <p className="form-error">{error}</p>}
      {saved && transcript === null && <p className="muted" role="status">{saved}</p>}
      {transcript !== null && working && <p className="muted"><button type="button" className="link-button" onClick={() => navigate(back)}>상담 화면으로</button></p>}
    </section>
  )
}

export default TranscriptPage
