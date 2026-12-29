import { useEffect, useRef, useState } from "react"

import { ApiError, deleteSeal, uploadSeal } from "../api"
import { clockText, dayText, todayISO } from "../format"
import { shrinkSeal } from "../image"
import { reloadSeal, useSeal } from "../seal"
import { setSettings, useSettings } from "../settings"
import { TRIAL } from "../trial"

// 설정의 '직인' 구역 (F25-q, 결정 157, 피드백 15번): 서류 맺음 부분의 '학교장 (직인)' 자리에 넣어 인쇄할 직인 그림을 등록, 변경, 삭제한다.
// 학교 공용 한 장이고 로그인한 상담사 누구나 다룬다(학교 구역의 값과 같다). 올린 그림은 둘레의 빈 곳을 잘라 내고 긴 변 600px PNG로 바꿔 보내고(image.ts), 서버는 암호로 저장한다.
// 미리 보기는 종이에 찍히는 크기(한 변 2.4cm) 그대로다. 「국립 각급 학교 관인규칙」 제2조와 별표: 초등학교, 중학교, 고등학교 등의 장의 직인은 한 변 2.4cm.
// 안내 한 줄의 근거: 같은 규칙 제10조는 인영을 인쇄해 쓰려면 기관장의 승인을 받고 사용 명세를 관인인쇄용지 관리대장에 적게 한다.
// 대전의 공립학교는 「대전광역시교육감 소관 공인 조례」 제9조가 이 규칙을 적용한다. 승인과 대장은 학교의 일이라 프로그램이 막지 않고 알리기만 한다.
// 베타 테스트 서버(APP_ENV=demo)는 여러 사람이 같이 쓰는 곳이라 실제 직인을 올리지 말라는 한 줄을 더 보인다
function SealSettings() {
  const seal = useSettings()?.school.seal ?? null
  const stamp = useSeal()
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [demo, setDemo] = useState(false)
  const today = todayISO()

  useEffect(() => {
    let alive = true
    fetch("/api/health")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { env?: string } | null) => { if (alive && data?.env === "demo") setDemo(true) })
      .catch(() => undefined)
    return () => { alive = false }
  }, [])

  async function run(job: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      await job()
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : "처리하지 못했습니다. 다시 해 주세요.")
    } finally {
      setBusy(false)
    }
  }

  function pick(file: File | undefined) {
    if (!file) return
    run(async () => {
      const next = await uploadSeal(await shrinkSeal(file), "seal.png")
      setSettings(next)
      reloadSeal(next.school.seal?.uploaded_at ?? null) // 같은 초 안에 바꿔도 새 그림을 다시 받게 한다(올린 때는 초까지라 그것만으로는 모른다)
    })
  }

  return (
    <div className="settings-block settings-seal">
      <h3>직인</h3>
      {seal !== null && (
        <div className="seal-current">
          <div className="seal-preview">
            {stamp.url !== null ? <img src={stamp.url} alt="등록한 직인 그림" /> : <span className="muted">불러오는 중…</span>}
          </div>
          <span className="muted settings-updated">등록: {seal.uploaded_by ?? ""} {dayText(seal.uploaded_at, today)} {clockText(seal.uploaded_at)}</span>
        </div>
      )}
      <div className="settings-actions">
        <button type="button" className="line-button" disabled={busy} onClick={() => input.current?.click()}>{seal === null ? "직인 그림 등록" : "변경"}</button>
        {seal !== null && <button type="button" className="line-button" disabled={busy} onClick={() => run(async () => setSettings(await deleteSeal()))}>삭제</button>}
        <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden aria-label="직인 그림 파일" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = "" }} />
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p className="muted">직인을 넣어 인쇄할 때는 학교의 관인 규정(학교장 승인, 관인 관리대장 기록)을 따릅니다.</p>
      {demo && <p className="muted">{TRIAL ? "체험판에는" : "베타 테스트 서버에는"} 실제 직인을 등록하지 마세요.</p>}
    </div>
  )
}

export default SealSettings
