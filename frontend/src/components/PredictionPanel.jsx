import { getTeamColor } from '../teamColors'

/**
 * Renders one independently-sorted ranked list (Grid, Win, or Podium).
 * `rows` must already be sorted by the caller - each panel owns its own
 * order, which is the whole point (previously Win and Podium shared one
 * Win-sorted list, so Podium looked scrambled).
 *
 * `results` (optional): {driver: actualResultRow} for a completed race, so
 * predicted vs. actual order is visible in this same list rather than only
 * on the separate Backtest tab. `actualKey` picks which field of the actual
 * result row to show (gridPosition for the grid panel, finishPosition for
 * win/podium) - `actualLabel` is its column header.
 */
export default function PredictionPanel({ title, sub, rows, rankKey, probKey, results, actualKey, actualLabel }) {
  const max = Math.max(...rows.map(r => r[probKey]), 1e-9)

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        <span className="sub">{sub}</span>
      </div>
      {results && <div className="actual-col-label">{actualLabel}</div>}
      <ul className={`rows ${results ? 'rows-with-actual' : ''}`}>
        {rows.map((r) => {
          const color = getTeamColor(r.team)
          const pct = r[probKey] * 100
          const rel = (r[probKey] / max) * 100
          const actual = results?.[r.driver]?.[actualKey]
          const predictedRank = r[rankKey]
          const matched = actual != null && Number(actual) === Number(predictedRank)
          return (
            <li className="row" key={r.driver}>
              <span className="pos">P{predictedRank}</span>
              <span className="swatch" style={{ '--team': color }} />
              <span className="driver">
                <span className="code">{r.driver}</span>
                <span className="team">{r.team}</span>
              </span>
              <span className="barwrap">
                <span className="bar" style={{ width: `${rel}%`, '--team': color }} />
              </span>
              <span className="pct">{pct < 0.1 ? pct.toFixed(3) : pct.toFixed(1)}%</span>
              {results && (
                <span className={`actual-value ${matched ? 'actual-match' : ''}`}>
                  {actual != null ? `P${actual}` : '-'}
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
