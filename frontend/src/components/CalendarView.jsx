function statusOf(eventDate) {
  return new Date(eventDate) < new Date() ? 'completed' : 'upcoming'
}

export default function CalendarView({ year, events, selectedEvent, onSelect }) {
  return (
    <section className="panel calendar-panel">
      <div className="panel-head">
        <h2>Season Calendar</h2>
        <span className="sub">{year} &middot; {events.length} Races</span>
      </div>
      <div className="calendar-grid">
        {events.map((e) => {
          const status = statusOf(e.eventDate)
          const active = e.event === selectedEvent
          return (
            <button
              key={e.event}
              className={`calendar-card ${status} ${active ? 'active' : ''}`}
              onClick={() => onSelect(e)}
            >
              <div className="calendar-card-top">
                <span className="calendar-round">R{e.round}</span>
                <span className={`calendar-status ${status}`}>{status === 'completed' ? 'Completed' : 'Upcoming'}</span>
              </div>
              <div className="calendar-name">{e.event}</div>
              <div className="calendar-meta">
                <span>{e.location}{e.location && e.country ? ', ' : ''}{e.country}</span>
                <span>{e.eventDate}</span>
              </div>
            </button>
          )
        })}
      </div>
    </section>
  )
}
