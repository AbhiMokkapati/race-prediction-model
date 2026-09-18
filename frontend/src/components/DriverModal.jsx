import { useEffect, useState } from 'react'
import { getTeamColor } from '../teamColors'

function DriverPhoto({ code, team }) {
  const [failed, setFailed] = useState(false)
  if (failed) {
    return (
      <div className="driver-modal-photo-fallback" style={{ '--team': getTeamColor(team) }}>
        {code[0]}
      </div>
    )
  }
  return (
    <img
      className="driver-modal-photo"
      src={`/api/drivers/photos/${code}.png`}
      alt=""
      onError={() => setFailed(true)}
    />
  )
}

const STAT_FIELDS = [
  { key: 'races', label: 'Races' },
  { key: 'wins', label: 'Wins' },
  { key: 'podiums', label: 'Podiums' },
  { key: 'poles', label: 'Poles' },
  { key: 'points', label: 'Points' },
  { key: 'avgFinish', label: 'Avg Finish' },
  { key: 'avgGrid', label: 'Avg Grid' },
]

export default function DriverModal({ driver, year, onClose }) {
  useEffect(() => {
    function onKey(e) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  if (!driver) return null

  const teamColor = getTeamColor(driver.team)

  return (
    <div className="driver-modal-backdrop" onClick={onClose}>
      <div
        className="driver-modal"
        style={{ '--team': teamColor }}
        onClick={(e) => e.stopPropagation()}
      >
        <button className="driver-modal-close" onClick={onClose} aria-label="Close">&times;</button>
        <div className="driver-modal-head">
          <DriverPhoto code={driver.driver} team={driver.team} />
          <div className="driver-modal-heading">
            <span className="driver-modal-name">{driver.fullName || driver.driver}</span>
            <span className="driver-modal-code">{driver.driver}</span>
            <span className="driver-modal-team">
              <span className="swatch inline" style={{ '--team': teamColor }} />
              {driver.team}
            </span>
            <span className="sub">{year} Season</span>
          </div>
        </div>
        <div className="driver-modal-stats">
          {STAT_FIELDS.map(f => (
            <div className="driver-modal-stat" key={f.key}>
              <span className="stat-label">{f.label}</span>
              <span className="stat-value">{driver[f.key] ?? '-'}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
