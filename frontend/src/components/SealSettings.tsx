import { useEffect, useRef, useState } from "react"

import { ApiError, deleteSeal, uploadSeal } from "../api"
import { clockText, dayText, todayISO } from "../format"
import { shrinkSeal } from "../image"
import { reloadSeal, useSeal } from "../seal"
import { setSettings, useSettings } from "../settings"
import { TRIAL } from "../trial"

// 학교 설정의 직인 등록. 그림의 여백을 잘라 보내고 서버에 암호화해서 저장한다
// 미리 보기는 종이에 찍히는 크기(한 변 2.4cm, 「국립 각급 학교 관인규칙」 제2조)와 같다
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
      .then((data: { env?: string } | null) => {
        if (alive && data?.env === "demo") setDemo(true)
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [])

  async function run(job: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      await job()
    } catch (err) {
      setError(
        err instanceof ApiError || err instanceof Error
          ? err.message
          : "처리하지 못했습니다. 다시 해 주세요.",
      )
    } finally {
      setBusy(false)
    }
  }

  function pick(file: File | undefined) {
    if (!file) return
    run(async () => {
      const next = await uploadSeal(await shrinkSeal(file), "seal.png")
      setSettings(next)
      // 등록 시각이 초 단위라 같은 초에 바꿔도 다시 받게 한다
      reloadSeal(next.school.seal?.uploaded_at ?? null)
    })
  }

  return (
    <div className="settings-block settings-seal">
      <h3>직인</h3>
      {seal !== null && (
        <div className="seal-current">
          <div className="seal-preview">
            {stamp.url !== null ? (
              <img src={stamp.url} alt="등록한 직인 그림" />
            ) : (
              <span className="muted">불러오는 중…</span>
            )}
          </div>
          <span className="muted settings-updated">
            등록: {seal.uploaded_by ?? ""} {dayText(seal.uploaded_at, today)}{" "}
            {clockText(seal.uploaded_at)}
          </span>
        </div>
      )}
      <div className="settings-actions">
        <button
          type="button"
          className="line-button"
          disabled={busy}
          onClick={() => input.current?.click()}
        >
          {seal === null ? "직인 그림 등록" : "변경"}
        </button>
        {seal !== null && (
          <button
            type="button"
            className="line-button"
            disabled={busy}
            onClick={() => run(async () => setSettings(await deleteSeal()))}
          >
            삭제
          </button>
        )}
        <input
          ref={input}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          hidden
          aria-label="직인 그림 파일"
          onChange={(e) => {
            pick(e.target.files?.[0])
            e.target.value = ""
          }}
        />
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <p className="muted">
        직인을 넣어 인쇄할 때는 학교의 관인 규정(학교장 승인, 관인 관리대장 기록)을 따릅니다.
      </p>
      {demo && (
        <p className="muted">
          {TRIAL ? "체험판에는" : "베타 테스트 서버에는"} 실제 직인을 등록하지 마세요.
        </p>
      )}
    </div>
  )
}

export default SealSettings
