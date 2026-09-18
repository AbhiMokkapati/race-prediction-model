import { useEffect, useMemo, useRef, useState } from 'react'

function statusOf(eventDate) {
  return eventDate && new Date(eventDate) < new Date() ? 'completed' : 'upcoming'
}

// Single popover trigger that replaces the old year+event <select> pair.
// Opens a searchable, round-ordered list of races for the chosen year so
// picking a race is "type a few letters, hit enter" instead of scrolling a
// several-hundred-option dropdown once multiple decades of seasons pile up.
export default function RacePicker({ seasons, selectedYear, selectedEvent, events, onSelectYear, onSelectEvent }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const rootRef = useRef(null)
  const inputRef = useRef(null)
  const activeYearRef = useRef(null)

  useEffect(() => {
    function onDocClick(e) {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false)
    }
    function onKey(e) {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  useEffect(() => {
    if (open) {
      setQuery('')
      setTimeout(() => {
        inputRef.current?.focus()
        activeYearRef.current?.scrollIntoView({ block: 'nearest', inline: 'center' })
      }, 0)
    }
  }, [open])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return events
    return events.filter(e =>
      e.event.toLowerCase().includes(q) ||
      String(e.round).includes(q) ||
      e.country?.toLowerCase().includes(q) ||
      e.location?.toLowerCase().includes(q)
    )
  }, [events, query])

  const current = events.find(e => e.event === selectedEvent)

  function pick(evt) {
    onSelectEvent(evt.event)
    setOpen(false)
  }

  return (
    <div className="race-picker-pop" ref={rootRef}>
      <button className="race-picker-trigger" onClick={() => setOpen(o => !o)}>
        <span className="race-picker-trigger-year">{selectedYear ?? '—'}</span>
        <span className="race-picker-trigger-sep">&middot;</span>
        <span className="race-picker-trigger-race">
          {current ? `R${current.round} · ${current.event}` : 'Select race'}
        </span>
        <span className="race-picker-caret">{open ? '▴' : '▾'}</span>
      </button>

      {open && (
        <div className="race-picker-panel">
          <div className="race-picker-years">
            {seasons.map(y => (
              <button
                key={y}
                ref={y === selectedYear ? activeYearRef : null}
                className={`race-picker-year ${y === selectedYear ? 'active' : ''}`}
                onClick={() => onSelectYear(Number(y))}
              >
                {y}
              </button>
            ))}
          </div>
          <input
            ref={inputRef}
            className="race-picker-search"
            placeholder="Search races, rounds, countries..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && filtered.length) pick(filtered[0])
            }}
          />
          <div className="race-picker-list">
            {filtered.length === 0 && <div className="race-picker-empty">No races match.</div>}
            {filtered.map(e => {
              const status = statusOf(e.eventDate)
              const active = e.event === selectedEvent
              return (
                <button
                  key={e.event}
                  className={`race-picker-item ${active ? 'active' : ''}`}
                  onClick={() => pick(e)}
                >
                  <span className="race-picker-item-round">R{e.round}</span>
                  <span className="race-picker-item-name">{e.event}</span>
                  <span className={`calendar-status ${status}`}>{status === 'completed' ? 'Done' : 'Upcoming'}</span>
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
