import { Link } from "react-router"

import { dateText, todayISO } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { RunSummary } from "../types"

// 점수 추이 (P4 4-3, design/CaseDetail.dc.html '점수 추이'). 검사마다 그래프 하나 — PHQ-A(0~27)와 GAD-7(0~21)은 척도가 달라 한 축에 겹치지 않는다.
// 점은 회차 순(실시일순)으로 같은 간격, 아래에 실시일. 절단점(검사 정의의 scoring.cutoff)은 점선. 위기 응답이 있던 회차는 점토색 점.
// 두 번 이상 실시한 검사만 그린다 — 한 점은 추이가 아니다. 진행 중 · 총점 없음은 점이 없다. 점을 누르면 그 결과 화면으로
const WIDTH = 620
const HEIGHT = 232
const PLOT = { left: 112, right: 562, top: 36, bottom: 198 } // 점이 놓이는 영역 — 0점이 bottom, 최고점이 top
const AXIS = { left: 44, right: 600 }
const MAX_LABELED = 6 // 이 수까지는 점마다 값 · 날짜를 적는다. 더 많으면 처음 · 끝 · 최고(가장 최근 것) · 위기 회차만 (나머지는 점에 마우스를 올리면)

type Series = { assessment: RunSummary["assessment"]; max: number; runs: RunSummary[] }

// 이력(최근순)을 검사별 · 오래된 순으로 묶는다
function seriesOf(runs: RunSummary[]): Series[] {
  const byAssessment = new Map<string, Series>()
  for (const run of [...runs].reverse()) {
    if (run.finished_at === null || run.total_score === null) {
      continue
    }
    const series = byAssessment.get(run.assessment.id) ?? { assessment: run.assessment, max: run.max_score, runs: [] }
    series.runs.push(run)
    byAssessment.set(run.assessment.id, series)
  }
  return [...byAssessment.values()].filter((series) => series.runs.length >= 2)
}

function TrendChart({ runs }: { runs: RunSummary[] }) {
  const list = seriesOf(runs)
  if (list.length === 0) {
    return null
  }
  return (
    <div className="trend">
      {list.map((series) => <OneChart key={series.assessment.id} series={series} />)}
    </div>
  )
}

function OneChart({ series }: { series: Series }) {
  const { assessment, max, runs } = series
  const n = runs.length
  const last = runs[n - 1]
  const today = todayISO() // 다른 해의 날짜엔 연도를 붙인다 — 아래 검사 이력 표와 같은 기준
  const x = (i: number) => PLOT.left + (i * (PLOT.right - PLOT.left)) / (n - 1)
  const y = (score: number) => PLOT.bottom - (score / max) * (PLOT.bottom - PLOT.top)
  const cutoff = assessment.cutoff
  const scores = runs.map((run) => run.total_score ?? 0)
  const highestAt = scores.lastIndexOf(Math.max(...scores)) // 최고점이 여럿이면 가장 최근 것 하나만
  const labeled = (i: number) => n <= MAX_LABELED || i === 0 || i === n - 1 || i === highestAt || runs[i].crisis_flag
  const points = runs.map((run, i) => `${x(i)},${y(run.total_score ?? 0)}`).join(" ")
  return (
    <figure className="trend-chart">
      <figcaption className="trend-head">
        <span className="trend-title">점수 추이 · {assessment.name}</span>
        <span className="trend-span">{dateText(runs[0].started_at, today)} – {dateText(last.started_at, today)} · {n}회</span>
      </figcaption>
      {/* role="group" + aria-label : 낭독기엔 그래프 이름 한 문장 + 점마다 링크(제목이 이름). 값은 아래 검사 이력 표에 다 있다 */}
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="group" aria-label={`${assessment.name} 점수 추이 ${n}회 — 자세한 값은 검사 이력 표`}>
        <line className="trend-axis" x1={AXIS.left} y1={PLOT.bottom} x2={AXIS.right} y2={PLOT.bottom} />
        <line className="trend-grid" x1={AXIS.left} y1={PLOT.top} x2={AXIS.right} y2={PLOT.top} />
        <text className="trend-tick" x={34} y={PLOT.bottom + 4} textAnchor="end">0</text>
        <text className="trend-tick" x={34} y={PLOT.top + 4} textAnchor="end">{max}</text>
        {cutoff !== null && (
          <>
            <line className="trend-cutoff" x1={AXIS.left} y1={y(cutoff)} x2={AXIS.right} y2={y(cutoff)} />
            <text className="trend-tick" x={34} y={y(cutoff) + 4} textAnchor="end">{cutoff}</text>
            {/* 글은 왼쪽 끝에 — 점은 PLOT.left부터 놓이므로 절단점 근처의 마지막 점 · 값과 겹치지 않는다 (검토 워크플로) */}
            <text className="trend-cutoff-label" x={AXIS.left + 2} y={y(cutoff) - 7} textAnchor="start">절단점 {cutoff}</text>
          </>
        )}
        <polyline className="trend-line" points={points} />
        {runs.map((run, i) => {
          const score = run.total_score ?? 0
          const title = [dateText(run.started_at, today), `${score}점`, run.band_label, run.total_prorated && "무응답 보정", run.crisis_flag && ALERT_LEVEL_LABEL.crisis]
            .filter(Boolean).join(" · ")
          return (
            // SVG 안의 링크: 점을 누르면 그 결과 화면으로. <title> : 마우스를 올리면 뜨는 설명. data-prorated : 무응답 보정 점은 점선 테두리
            <Link key={run.id} to={`/runs/${run.id}`} className="trend-point" data-crisis={run.crisis_flag} data-last={i === n - 1} data-prorated={run.total_prorated}>
              <title>{title}</title>
              <circle className="trend-hit" cx={x(i)} cy={y(score)} r={14} />
              {run.crisis_flag && <circle className="trend-ring" cx={x(i)} cy={y(score)} r={8} />}  {/* 위기 응답 회차는 바깥 고리도 — 흑백 · 인쇄에서 채운 마지막 점과 갈리게 (F4-4) */}
              <circle className="trend-dot" cx={x(i)} cy={y(score)} r={run.crisis_flag || i === n - 1 ? 4.6 : 3.6} />
              {labeled(i) && <text className="trend-value" x={x(i)} y={y(score) - 14} textAnchor="middle">{score}</text>}
              {labeled(i) && <text className="trend-date" x={x(i)} y={218} textAnchor="middle">{dateText(run.started_at, today)}</text>}
            </Link>
          )
        })}
      </svg>
    </figure>
  )
}

export default TrendChart
