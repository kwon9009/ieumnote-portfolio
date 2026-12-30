import { useState } from "react"
import { Link } from "react-router"

import { dateText, todayISO } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { RunSummary } from "../types"

const WIDTH = 620
const HEIGHT = 232
const PLOT = { left: 112, right: 562, top: 36, bottom: 198 } // 점이 놓이는 영역
const AXIS = { left: 44, right: 600 }
const LABEL_GAP = 62 // 날짜 하나가 차지하는 폭. 이보다 가까운 점에는 글자를 적지 않는다
const CHARTS_SHOWN = 2 // 처음에 보여 줄 그래프 수(최근에 실시한 검사부터)
const MAX_LABELED = 6 // 점이 이보다 많으면 처음, 끝, 최고점, 위기 회차에만 글자를 적는다

type Series = { assessment: RunSummary["assessment"]; max: number; runs: RunSummary[] }

// 최신순 이력을 검사별로 묶어 오래된 순으로 바꾼다
function seriesOf(runs: RunSummary[]): Series[] {
  const byAssessment = new Map<string, Series>()
  for (const run of [...runs].reverse()) {
    if (run.finished_at === null || run.total_score === null || run.max_score === null) {
      continue // 총점이 없는 실시는 그리지 않는다
    }
    const series = byAssessment.get(run.assessment.id) ?? {
      assessment: run.assessment,
      max: run.max_score,
      runs: [],
    }
    series.runs.push(run)
    byAssessment.set(run.assessment.id, series)
  }
  const latest = (series: Series) => series.runs[series.runs.length - 1].started_at
  return [...byAssessment.values()]
    .filter((series) => series.runs.length >= 2)
    .sort((a, b) => latest(b).localeCompare(latest(a)))
}

// 글자를 적을 점을 끝, 처음, 최고점, 위기 회차 순으로 고르고, 이미 고른 점과 겹치면 뺀다
function labeledPoints(
  runs: RunSummary[],
  highestAt: number,
  x: (i: number) => number,
): Set<number> {
  const n = runs.length
  const crisis = runs
    .map((run, i) => (run.crisis_flag ? i : -1))
    .filter((i) => i >= 0)
    .reverse()
  const rest = n <= MAX_LABELED ? runs.map((_, i) => i) : []
  const kept: number[] = []
  for (const i of [n - 1, 0, highestAt, ...crisis, ...rest]) {
    if (!kept.includes(i) && kept.every((k) => Math.abs(x(k) - x(i)) >= LABEL_GAP)) {
      kept.push(i)
    }
  }
  return new Set(kept)
}

// 검사별 점수 추이. 검사마다 만점이 달라 그래프를 나눈다
// 점수가 둘 이상인 검사만 그리고, 절단점은 점선으로 표시한다
function TrendChart({ runs }: { runs: RunSummary[] }) {
  const list = seriesOf(runs)
  const [all, setAll] = useState(false)
  if (list.length === 0) {
    return null
  }
  // 감춘 그래프도 인쇄에는 나오도록 모두 그려 둔다
  return (
    <div className="trend" data-all={all}>
      {list.map((series) => (
        <OneChart key={series.assessment.id} series={series} />
      ))}
      {list.length > CHARTS_SHOWN && (
        <button
          type="button"
          className="link-button trend-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "그래프 접기" : "그래프 더 보기"}
        </button>
      )}
    </div>
  )
}

function OneChart({ series }: { series: Series }) {
  const { assessment, max, runs } = series
  const n = runs.length
  const today = todayISO()
  const x = (i: number) => PLOT.left + (i * (PLOT.right - PLOT.left)) / (n - 1)
  const y = (score: number) => PLOT.bottom - (score / max) * (PLOT.bottom - PLOT.top)
  const cutoff = assessment.cutoff
  const scores = runs.map((run) => run.total_score ?? 0)
  const highestAt = scores.lastIndexOf(Math.max(...scores)) // 최고점이 여럿이면 가장 최근 것
  const marked = labeledPoints(runs, highestAt, x)
  const labeled = (i: number) => marked.has(i)
  const points = runs.map((run, i) => `${x(i)},${y(run.total_score ?? 0)}`).join(" ")
  return (
    <figure className="trend-chart">
      <figcaption className="trend-head">
        <span className="trend-title">{assessment.name} 점수 추이</span>
      </figcaption>
      {/* 값은 아래 표에 모두 있어 그래프에는 이름만 붙인다 */}
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="group"
        aria-label={`${assessment.name} 점수 추이 ${n}회. 자세한 값은 검사 이력 표에`}
      >
        <line
          className="trend-axis"
          x1={AXIS.left}
          y1={PLOT.bottom}
          x2={AXIS.right}
          y2={PLOT.bottom}
        />
        <line className="trend-grid" x1={AXIS.left} y1={PLOT.top} x2={AXIS.right} y2={PLOT.top} />
        <text className="trend-tick" x={34} y={PLOT.bottom + 4} textAnchor="end">
          0
        </text>
        <text className="trend-tick" x={34} y={PLOT.top + 4} textAnchor="end">
          {max}
        </text>
        {cutoff !== null && (
          <>
            <line
              className="trend-cutoff"
              x1={AXIS.left}
              y1={y(cutoff)}
              x2={AXIS.right}
              y2={y(cutoff)}
            />
            <text className="trend-tick" x={34} y={y(cutoff) + 4} textAnchor="end">
              {cutoff}
            </text>
            <text
              className="trend-cutoff-label"
              x={AXIS.left + 2}
              y={y(cutoff) - 7}
              textAnchor="start"
            >
              절단점 {cutoff}
            </text>
          </>
        )}
        <polyline className="trend-line" points={points} />
        {runs.map((run, i) => {
          const score = run.total_score ?? 0
          const title = [
            dateText(run.started_at, today),
            `${score}점`,
            run.band_label,
            run.total_prorated && "무응답 보정",
            run.crisis_flag && ALERT_LEVEL_LABEL.crisis,
          ]
            .filter(Boolean)
            .join(", ")
          return (
            <Link
              key={run.id}
              to={`/runs/${run.id}`}
              className="trend-point"
              data-crisis={run.crisis_flag}
              data-last={i === n - 1}
              data-prorated={run.total_prorated}
            >
              <title>{title}</title>
              <circle className="trend-hit" cx={x(i)} cy={y(score)} r={14} />
              {/* 흑백으로 인쇄해도 구분되게 고리를 두른다 */}
              {run.crisis_flag && <circle className="trend-ring" cx={x(i)} cy={y(score)} r={8} />}
              <circle
                className="trend-dot"
                cx={x(i)}
                cy={y(score)}
                r={run.crisis_flag || i === n - 1 ? 4.6 : 3.6}
              />
              {labeled(i) && (
                <text className="trend-value" x={x(i)} y={y(score) - 14} textAnchor="middle">
                  {score}
                </text>
              )}
              {labeled(i) && (
                <text className="trend-date" x={x(i)} y={218} textAnchor="middle">
                  {dateText(run.started_at, today)}
                </text>
              )}
            </Link>
          )
        })}
      </svg>
    </figure>
  )
}

export default TrendChart
