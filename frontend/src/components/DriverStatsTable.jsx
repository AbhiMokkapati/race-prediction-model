import { useState } from 'react'
import { getTeamColor } from '../teamColors'
import DriverModal from './DriverModal'

function DriverAvatar({ code, team }) {
  const [failed, setFailed] = useState(false)
  if (failed) {
    return <span className="avatar-fallback" style={{ '--team': getTeamColor(team) }}>{code[0]}</span>
  }
  return (
    <img
      className="avatar"
      src={`/api/drivers/photos/${code}.png`}
      alt=""
      onError={() => setFailed(true)}
    />
  )
}

const COLUMNS = [
  { key: 'driver', label: 'Driver', numeric: false },
  { key: 'team', label: 'Team', numeric: false },
  { key: 'races', label: 'Races', numeric: true },
  { key: 'wins', label: 'Wins', numeric: true },
  { key: 'podiums', label: 'Podiums', numeric: true },
  { key: 'poles', label: 'Poles', numeric: true },
  { key: 'points', label: 'Points', numeric: true },
  { key: 'avgFinish', label: 'Avg Finish', numeric: true },
  { key: 'avgGrid', label: 'Avg Grid', numeric: true },
]

export default function DriverStatsTable({ rows, year }) {
  const [sortKey, setSortKey] = useState('points')
  const [sortDir, setSortDir] = useState('desc')
  const [selectedDriver, setSelectedDriver] = useState(null)

  function toggleSort(key) {
    if (key === sortKey) {
      setSortDir(d => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortKey(key)
      // Lower is better for avgFinish/avgGrid - default those ascending
      setSortDir(key === 'avgFinish' || key === 'avgGrid' ? 'asc' : 'desc')
    }
  }

  const sorted = [...rows].sort((a, b) => {
    const av = a[sortKey]
    const bv = b[sortKey]
    if (av == null) return 1
    if (bv == null) return -1
    if (typeof av === 'string') {
      return sortDir === 'asc' ? av.localeCompare(bv) : bv.localeCompare(av)
    }
    return sortDir === 'asc' ? av - bv : bv - av
  })

  return (
    <section className="panel stats-panel">
      <div className="panel-head">
        <h2>Driver Standings</h2>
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
            {sorted.map((r) => (
              <tr key={r.driver} className="clickable-row" onClick={() => setSelectedDriver(r)}>
                <td className="driver-cell">
                  <DriverAvatar code={r.driver} team={r.team} />
                  <span className="swatch inline" style={{ '--team': getTeamColor(r.team) }} />
                  <span className="code">{r.driver}</span>
                </td>
                <td className="team-cell">{r.team}</td>
                <td className="numeric">{r.races}</td>
                <td className="numeric">{r.wins}</td>
                <td className="numeric">{r.podiums}</td>
                <td className="numeric">{r.poles}</td>
                <td className="numeric">{r.points}</td>
                <td className="numeric">{r.avgFinish ?? '-'}</td>
                <td className="numeric">{r.avgGrid ?? '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {selectedDriver && (
        <DriverModal driver={selectedDriver} year={year} onClose={() => setSelectedDriver(null)} />
      )}
    </section>
  )
}
