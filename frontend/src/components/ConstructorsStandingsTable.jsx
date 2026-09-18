import { useMemo, useState } from 'react'
import { getTeamColor } from '../teamColors'

export const COLUMNS = [
  { key: 'team', label: 'Team', numeric: false },
  { key: 'driverCodes', label: 'Drivers', numeric: false },
  { key: 'races', label: 'Races', numeric: true },
  { key: 'wins', label: 'Wins', numeric: true },
  { key: 'podiums', label: 'Podiums', numeric: true },
  { key: 'poles', label: 'Poles', numeric: true },
  { key: 'points', label: 'Points', numeric: true },
]

// Driver-level season stats already carry each driver's team, so the
// constructors' championship is just those rows grouped and summed - no
// extra backend endpoint needed.
export function groupByConstructor(rows) {
  const byTeam = new Map()
  for (const r of rows) {
    const entry = byTeam.get(r.team) ?? {
      team: r.team, driverCodes: [], races: 0, wins: 0, podiums: 0, poles: 0, points: 0,
    }
    entry.driverCodes.push(r.driver)
    entry.races += r.races ?? 0
    entry.wins += r.wins ?? 0
    entry.podiums += r.podiums ?? 0
    entry.poles += r.poles ?? 0
    entry.points += r.points ?? 0
    byTeam.set(r.team, entry)
  }
  return [...byTeam.values()].map(e => ({ ...e, points: Math.round(e.points * 10) / 10 }))
}

// Extracted as a standalone pure function (rather than inlined in the
// component) specifically so it's unit-testable against COLUMNS' actual key
// list without rendering - the sort key vs. data field name mismatch bug
// this guards against (regression test: ConstructorsStandingsTable.test.js)
// produced no error, just a silently-inert sort click, which a render-only
// test could easily miss.
export function sortTeams(teams, sortKey, sortDir) {
  return [...teams].sort((a, b) => {
    let av = a[sortKey]
    let bv = b[sortKey]
    if (Array.isArray(av)) {
      av = av.join(' / ')
      bv = bv.join(' / ')
    }
    if (typeof av === 'string') {
      return sortDir === 'asc' ? av.localeCompare(bv) : bv.localeCompare(av)
    }
    return sortDir === 'asc' ? av - bv : bv - av
  })
}

export default function ConstructorsStandingsTable({ rows, year }) {
  const [sortKey, setSortKey] = useState('points')
  const [sortDir, setSortDir] = useState('desc')

  const teams = useMemo(() => groupByConstructor(rows), [rows])

  function toggleSort(key) {
    if (key === sortKey) {
      setSortDir(d => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortKey(key)
      setSortDir('desc')
    }
  }

  const sorted = sortTeams(teams, sortKey, sortDir)

  return (
    <section className="panel stats-panel">
      <div className="panel-head">
        <h2>Constructors Standings</h2>
        <span className="sub">{year} Season</span>
      </div>
      <div className="stats-table-wrap">
        <table className="stats-table">
          <thead>
            <tr>
              {COLUMNS.map(col => (
                <th
                  key={col.key}
                  className={col.numeric ? 'numeric' : ''}
                  onClick={() => toggleSort(col.key)}
                >
                  {col.label}
                  {sortKey === col.key && (sortDir === 'desc' ? ' ↓' : ' ↑')}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((t) => (
              <tr key={t.team}>
                <td className="driver-cell">
                  <span className="swatch inline" style={{ '--team': getTeamColor(t.team) }} />
                  <span className="code">{t.team}</span>
                </td>
                <td className="team-cell">{t.driverCodes.join(' / ')}</td>
                <td className="numeric">{t.races}</td>
                <td className="numeric">{t.wins}</td>
                <td className="numeric">{t.podiums}</td>
                <td className="numeric">{t.poles}</td>
                <td className="numeric">{t.points}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
