import { getTeamColor } from '../teamColors'

/**
 * Renders one independently-sorted ranked list (Grid, Win, or Podium).
 * `rows` must already be sorted by the caller - each panel owns its own
 * order, which is the whole point (previously Win and Podium shared one
 * Win-sorted list, so Podium looked scrambled).
 */
export default function PredictionPanel({ title, sub, rows, rankKey, probKey }) {
  const max = Math.max(...rows.map(r => r[probKey]), 1e-9)

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        <span className="sub">{sub}</span>
      </div>
      <ul className="rows">
        {rows.map((r) => {
          const color = getTeamColor(r.team)
          const pct = r[probKey] * 100
          const rel = (r[probKey] / max) * 100
          return (
            <li className="row" key={r.driver}>
              <span className="pos">P{r[rankKey]}</span>
              <span className="swatch" style={{ '--team': color }} />
              <span className="driver">
                <span className="code">{r.driver}</span>
                <span className="team">{r.team}</span>
              </span>
              <span className="barwrap">
                <span className="bar" style={{ width: `${rel}%`, '--team': color }} />
              </span>
              <span className="pct">{pct < 0.1 ? pct.toFixed(3) : pct.toFixed(1)}%</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
