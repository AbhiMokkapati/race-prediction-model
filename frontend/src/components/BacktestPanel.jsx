import { getTeamColor } from '../teamColors'

function Flag({ ok }) {
  if (ok == null) return <span className="flag flag-na">-</span>
  return <span className={`flag ${ok ? 'flag-good' : 'flag-bad'}`}>{ok ? '✓' : '✕'}</span>
}

function SplitNote({ heldOut }) {
  if (heldOut !== false) return null
  return (
    <div className="split-note">
      This season was part of the model's training data, so accuracy here is optimistic.
    </div>
  )
}

function RaceDetail({ backtest }) {
  return (
    <section className="panel backtest-detail">
      <div className="panel-head">
        <h2>Predicted vs Actual</h2>
        <span className="sub">{backtest.event} {backtest.year}</span>
      </div>
      <SplitNote heldOut={backtest.heldOut} />
      <div className="backtest-summary">
        <div className="stat-tile">
          <span className="stat-label">Winner</span>
          <Flag ok={backtest.winnerCorrect} />
          <span className="stat-note">
            {backtest.actualWinner ?? '?'} {backtest.predictedWinner !== backtest.actualWinner && `(predicted ${backtest.predictedWinner ?? '?'})`}
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-label">Podium hits</span>
          <span className="stat-value">{backtest.podiumHits ?? '-'}/3</span>
        </div>
        <div className="stat-tile">
          <span className="stat-label">Pole</span>
          <Flag ok={backtest.poleCorrect} />
        </div>
        <div className="stat-tile">
          <span className="stat-label">Grid MAE</span>
          <span className="stat-value">{backtest.gridMae ?? '-'}</span>
        </div>
      </div>
      <div className="stats-table-wrap">
        <table className="stats-table">
          <thead>
            <tr>
              <th>Driver</th>
              <th className="numeric">Actual Finish</th>
              <th className="numeric">Predicted Win Rank</th>
              <th className="numeric">Win Prob</th>
              <th className="numeric">Predicted Grid</th>
              <th className="numeric">Actual Grid</th>
              <th className="numeric">Points</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {(backtest.drivers ?? []).map(r => (
              <tr key={r.driver}>
                <td className="driver-cell">
                  <span className="swatch inline" style={{ '--team': getTeamColor(r.team) }} />
                  <span className="code">{r.driver}</span>
                </td>
                <td className="numeric">{r.actualFinish ?? '-'}</td>
                <td className="numeric">{r.predictedWinRank ?? '-'}</td>
                <td className="numeric">{r.winProbability != null ? `${(r.winProbability * 100).toFixed(1)}%` : '-'}</td>
                <td className="numeric">{r.predictedGrid ?? '-'}</td>
                <td className="numeric">{r.actualGrid ?? '-'}</td>
                <td className="numeric">{r.actualPoints ?? '-'}</td>
                <td>{r.actualStatus ?? '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function SeasonTrend({ season, onBackfill, backfillDisabled }) {
  const maxMae = Math.max(...season.races.map(r => r.gridMae ?? 0), 1e-9)

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Season Trend</h2>
        <span className="sub">{season.year} &middot; {season.raceCount} backtestable races</span>
        {onBackfill && (
          <button className="jump-btn backtest-backfill-btn" onClick={onBackfill} disabled={backfillDisabled}>
            Backfill this season
          </button>
        )}
      </div>
      <SplitNote heldOut={season.heldOut} />
      {season.raceCount === 0 && (
        <div className="empty-state">
          No backtestable races cached yet for this season - run a backfill to compute predictions
          and pull actual results for every past race.
        </div>
      )}
      <div className="backtest-summary">
        <div className="stat-tile">
          <span className="stat-label">Winner accuracy</span>
          <span className="stat-value">{season.winnerAccuracy != null ? `${(season.winnerAccuracy * 100).toFixed(0)}%` : '-'}</span>
        </div>
        <div className="stat-tile">
          <span className="stat-label">Avg podium hits</span>
          <span className="stat-value">{season.avgPodiumHits ?? '-'}/3</span>
        </div>
        <div className="stat-tile">
          <span className="stat-label">Pole accuracy</span>
          <span className="stat-value">{season.poleAccuracy != null ? `${(season.poleAccuracy * 100).toFixed(0)}%` : '-'}</span>
        </div>
        <div className="stat-tile">
          <span className="stat-label">Avg grid MAE</span>
          <span className="stat-value">{season.avgGridMae ?? '-'}</span>
        </div>
      </div>
      <ul className="rows backtest-rows">
        {season.races.map((r, i) => {
          const rel = maxMae > 0 ? ((r.gridMae ?? 0) / maxMae) * 100 : 0
          return (
            <li className="row backtest-row" key={`${r.year}-${r.event}`} title={r.event}>
              <span className="pos">{i + 1}</span>
              <span className="driver backtest-event">
                <span className="code">{r.event}</span>
              </span>
              <Flag ok={r.winnerCorrect} />
              <span className="stat-note">{r.podiumHits ?? '-'}/3 podium</span>
              <span className="barwrap">
                <span className="bar" style={{ width: `${rel}%` }} />
              </span>
              <span className="pct">{r.gridMae != null ? `MAE ${r.gridMae}` : 'no grid data'}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

const pct = (v) => (v != null ? `${(v * 100).toFixed(0)}%` : '-')

function yearRange(years) {
  if (!years?.length) return ''
  return years.length === 1 ? `${years[0]}` : `${years[0]}\u2013${years[years.length - 1]}`
}

function AllTimeTrend({ allTime }) {
  const maxAcc = Math.max(...allTime.seasons.map(s => s.winnerAccuracy ?? 0), 1e-9)
  const split = allTime.split

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Historical Trend</h2>
        <span className="sub">All seasons &middot; {allTime.totalRaces} races</span>
      </div>
      {split ? (
        <div className="backtest-summary">
          <div className="stat-tile">
            <span className="stat-label">Held-out seasons ({yearRange(split.heldOut.years)})</span>
            <span className="stat-value">{pct(split.heldOut.winnerAccuracy)}</span>
            <span className="stat-note">{split.heldOut.raceCount} races the model never saw</span>
          </div>
          <div className="stat-tile">
            <span className="stat-label">Trained-on seasons ({yearRange(split.trainedOn.years)})</span>
            <span className="stat-value">{pct(split.trainedOn.winnerAccuracy)}</span>
            <span className="stat-note">{split.trainedOn.raceCount} races, in-sample (optimistic)</span>
          </div>
        </div>
      ) : (
        <div className="split-note">
          {allTime.overallWinnerAccuracy != null ? `${pct(allTime.overallWinnerAccuracy)} overall winner accuracy` : 'no data yet'}
        </div>
      )}
      <ul className="rows backtest-rows">
        {allTime.seasons.map(s => {
          const rel = maxAcc > 0 ? ((s.winnerAccuracy ?? 0) / maxAcc) * 100 : 0
          return (
            <li className="row backtest-row" key={s.year}>
              <span className="pos">{s.year}</span>
              <span className="driver backtest-event">
                <span className="code">{s.raceCount} races</span>
                {s.heldOut != null && (
                  <span className={`split-tag ${s.heldOut ? 'split-tag-heldout' : ''}`}>
                    {s.heldOut ? 'held out' : 'trained on'}
                  </span>
                )}
              </span>
              <span className="barwrap">
                <span className={`bar ${s.heldOut === false ? 'bar-insample' : ''}`} style={{ width: `${rel}%` }} />
              </span>
              <span className="pct">{pct(s.winnerAccuracy)}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export default function BacktestPanel({
  raceBacktest, seasonBacktest, allTimeBacktest,
  canFetchResults, onFetchResults, onBackfill, backfillDisabled,
}) {
  return (
    <div className="backtest-view">
      {raceBacktest ? (
        <RaceDetail backtest={raceBacktest} />
      ) : (
        <section className="panel">
          <div className="panel-head">
            <h2>Predicted vs Actual</h2>
          </div>
          <div className="empty-state">
            {canFetchResults
              ? <button className="jump-btn" onClick={onFetchResults}>Fetch actual results for this race</button>
              : 'Not backtestable yet - this race has no cached predictions and/or hasn\'t finished.'}
          </div>
        </section>
      )}

      {seasonBacktest && (
        <SeasonTrend season={seasonBacktest} onBackfill={onBackfill} backfillDisabled={backfillDisabled} />
      )}
      {allTimeBacktest && allTimeBacktest.totalRaces > 0 && <AllTimeTrend allTime={allTimeBacktest} />}
    </div>
  )
}
