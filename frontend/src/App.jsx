import { useEffect, useRef, useState } from 'react'
import PredictionPanel from './components/PredictionPanel'
import ReplayView from './components/ReplayView'
import DriverStatsTable from './components/DriverStatsTable'
import ConstructorsStandingsTable from './components/ConstructorsStandingsTable'
import CalendarView from './components/CalendarView'
import BacktestPanel from './components/BacktestPanel'
import JobBanner from './components/JobBanner'
import RacePicker from './components/RacePicker'
import {
  getCurrentRaces, getSeasons, getEvents, getPredictions, refreshPredictions,
  getReplay, buildReplay, getSeasonStats, refreshSeasonStats, getJob,
  getResults, refreshResults, getRaceBacktest, getSeasonBacktest, getAllTimeBacktest, backfillSeason,
} from './api'

const JOB_POLL_MS = 3000

export default function App() {
  const [seasons, setSeasons] = useState([])
  const [events, setEvents] = useState([])
  const [currentRaces, setCurrentRaces] = useState(null) // { upcoming, completed } - for quick-jump buttons

  const [selectedYear, setSelectedYear] = useState(null)
  const [selectedEvent, setSelectedEvent] = useState(null)

  const [view, setView] = useState('predictions') // 'predictions' | 'replay' | 'drivers' | 'constructors' | 'backtest' | 'calendar'

  // Each piece of data is tracked alongside the key (race/season) it belongs
  // to, so a selection change can show the *previous* selection's data,
  // dimmed, instead of blanking to an empty state - most of the time
  // (thanks to backend eager prefetch of the common case) the new data
  // arrives fast enough that this dimming is barely visible; the rest of
  // the time it's a much softer wait than a blank "Loading..." screen.
  const [predictions, setPredictions] = useState(null)
  const [predictionsKey, setPredictionsKey] = useState(null)
  const [replay, setReplay] = useState(null)
  const [replayKey, setReplayKey] = useState(null)
  const [seasonStats, setSeasonStats] = useState(null)
  const [statsKey, setStatsKey] = useState(null)

  // Actual results for the selected race, shown alongside predictions on the
  // Predictions tab itself (not just the separate Backtest tab) so a
  // completed race's predicted vs. actual order is visible in one place.
  // Loaded read-only (never auto-triggers a fetch job) so it can run
  // alongside the predictions-loading effect without both racing to drive
  // the single shared job-polling state.
  const [results, setResults] = useState(null)
  const [resultsKey, setResultsKey] = useState(null)

  const [raceBacktest, setRaceBacktest] = useState(null)
  const [seasonBacktest, setSeasonBacktest] = useState(null)
  const [allTimeBacktest, setAllTimeBacktest] = useState(null)
  const [backtestKey, setBacktestKey] = useState(null)

  const [job, setJob] = useState(null)
  const [error, setError] = useState(null)

  const pollRef = useRef(null)

  // ---- On open: resolve seasons + current races (cheap), default to upcoming ----
  useEffect(() => {
    getSeasons().then(setSeasons).catch(e => setError(String(e)))
    getCurrentRaces().then((races) => {
      setCurrentRaces(races)
      const defaultRace = races.upcoming || races.completed
      if (defaultRace) {
        setSelectedYear(defaultRace.year)
        setSelectedEvent(defaultRace.event)
      }
    }).catch(e => setError(String(e)))
  }, [])

  // ---- Load the event list whenever the selected season changes ----
  useEffect(() => {
    if (selectedYear == null) return
    getEvents(selectedYear).then((evts) => {
      setEvents(evts)
      // Keep current selection if it's still in this season's list, else default to round 1
      setSelectedEvent((prev) => {
        if (prev && evts.some(e => e.event === prev)) return prev
        return evts[0]?.event ?? null
      })
    }).catch(e => setError(String(e)))
  }, [selectedYear])

  const selectedRace = (selectedYear != null && selectedEvent)
    ? { year: selectedYear, event: selectedEvent, ...events.find(e => e.event === selectedEvent) }
    : null

  const raceKey = selectedRace ? `${selectedRace.year}:${selectedRace.event}` : null

  const isPastRace = selectedRace?.eventDate
    ? new Date(selectedRace.eventDate) < new Date()
    : false

  // Replay only makes sense for a race that's already happened.
  useEffect(() => {
    if (!isPastRace && view === 'replay') setView('predictions')
  }, [isPastRace, view])

  // ---- Auto-detect + fetch on open, if needed (predictions) ----
  useEffect(() => {
    if (!selectedRace || view !== 'predictions' || predictionsKey === raceKey) return
    stopPolling()
    setError(null)
    setJob(null)
    loadOrRefreshPredictions(selectedRace)
    return stopPolling
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raceKey, view])

  // ---- Load actual results for a past race, read-only (no job trigger) ----
  useEffect(() => {
    if (!selectedRace || view !== 'predictions' || !isPastRace || resultsKey === raceKey) return
    const key = raceKey
    getResults(selectedRace.year, selectedRace.event)
      .then((data) => { setResults(data); setResultsKey(key) })
      .catch(() => { setResults(null); setResultsKey(key) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raceKey, view, isPastRace])

  // ---- Auto-detect + fetch on open, if needed (replay) ----
  useEffect(() => {
    if (!selectedRace || view !== 'replay' || replayKey === raceKey) return
    stopPolling()
    setError(null)
    setJob(null)
    loadOrBuildReplay(selectedRace)
    return stopPolling
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raceKey, view])

  // ---- Auto-detect + fetch on open, if needed (driver/constructor stats - per season, not per race) ----
  useEffect(() => {
    if (selectedYear == null || (view !== 'drivers' && view !== 'constructors') || statsKey === selectedYear) return
    stopPolling()
    setError(null)
    setJob(null)
    loadOrRefreshSeasonStats(selectedYear)
    return stopPolling
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedYear, view])

  // ---- Auto-detect + fetch on open, if needed (backtest - per race + season + all-time) ----
  useEffect(() => {
    if (!selectedRace || view !== 'backtest' || backtestKey === raceKey) return
    setError(null)
    loadBacktest(selectedRace)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raceKey, view])

  function stopPolling() {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = null
  }

  function pollJob(jobId, onDone) {
    pollRef.current = setInterval(async () => {
      try {
        const j = await getJob(jobId)
        setJob(j)
        if (j.status === 'done') {
          stopPolling()
          setJob(null)
          onDone()
        } else if (j.status === 'failed') {
          stopPolling()
        }
      } catch (e) {
        stopPolling()
        setError(String(e))
      }
    }, JOB_POLL_MS)
  }

  async function loadOrRefreshPredictions(race) {
    const key = `${race.year}:${race.event}`
    try {
      const data = await getPredictions(race.year, race.event)
      setPredictions(data)
      setPredictionsKey(key)
    } catch {
      // Not cached yet - automatically kick off a fetch, triggered by opening
      // the app / selecting this race, never by a background schedule.
      try {
        const { jobId } = await refreshPredictions(race.year, race.event)
        setJob({ status: 'running', progress_text: 'Starting...' })
        pollJob(jobId, async () => {
          const data = await getPredictions(race.year, race.event)
          setPredictions(data)
          setPredictionsKey(key)
        })
      } catch (e) {
        setError(String(e))
      }
    }
  }

  async function loadOrBuildReplay(race) {
    const key = `${race.year}:${race.event}`
    try {
      const data = await getReplay(race.year, race.event)
      setReplay(data)
      setReplayKey(key)
    } catch {
      try {
        const { jobId } = await buildReplay(race.year, race.event)
        setJob({ status: 'running', progress_text: 'Starting...' })
        pollJob(jobId, async () => {
          const data = await getReplay(race.year, race.event)
          setReplay(data)
          setReplayKey(key)
        })
      } catch (e) {
        setError(String(e))
      }
    }
  }

  async function loadOrRefreshSeasonStats(year) {
    try {
      const data = await getSeasonStats(year)
      setSeasonStats(data)
      setStatsKey(year)
    } catch {
      try {
        const { jobId } = await refreshSeasonStats(year)
        setJob({ status: 'running', progress_text: 'Starting...' })
        pollJob(jobId, async () => {
          const data = await getSeasonStats(year)
          setSeasonStats(data)
          setStatsKey(year)
        })
      } catch (e) {
        setError(String(e))
      }
    }
  }

  async function loadBacktest(race) {
    const key = `${race.year}:${race.event}`
    try {
      const rb = await getRaceBacktest(race.year, race.event)
      setRaceBacktest(rb)
    } catch {
      setRaceBacktest(null)
    }
    try {
      setSeasonBacktest(await getSeasonBacktest(race.year))
    } catch {
      setSeasonBacktest(null)
    }
    try {
      setAllTimeBacktest(await getAllTimeBacktest())
    } catch {
      setAllTimeBacktest(null)
    }
    setBacktestKey(key)
  }

  async function fetchResultsAndBacktest(race) {
    const key = `${race.year}:${race.event}`
    try {
      const { jobId } = await refreshResults(race.year, race.event)
      setJob({ status: 'running', progress_text: 'Starting...' })
      pollJob(jobId, () => {
        loadBacktest(race)
        getResults(race.year, race.event)
          .then((data) => { setResults(data); setResultsKey(key) })
          .catch(() => {})
      })
    } catch (e) {
      setError(String(e))
    }
  }

  async function runBackfill(year) {
    try {
      const { jobId } = await backfillSeason(year)
      setJob({ status: 'running', progress_text: 'Starting backfill...' })
      pollJob(jobId, () => { if (selectedRace) loadBacktest(selectedRace) })
    } catch (e) {
      setError(String(e))
    }
  }

  function jumpTo(race) {
    if (!race) return
    setSelectedYear(race.year)
    setSelectedEvent(race.event)
  }

  const resultsByDriver = (results && resultsKey === raceKey)
    ? Object.fromEntries(results.map(r => [r.driver, r]))
    : null

  const predictionsStale = predictions != null && predictionsKey !== raceKey
  const replayStale = replay != null && replayKey !== raceKey
  const statsStale = seasonStats != null && statsKey !== selectedYear

  return (
    <div className="page">
      <div className="hero">
        <div>
          <p className="eyebrow">F1 Prediction</p>
          <h1>{selectedRace ? selectedRace.event : 'Loading...'}</h1>
          {selectedRace && (
            <div className="hero-meta">
              <span>{selectedRace.year} Season &middot; Round {selectedRace.round}</span>
              <span>{selectedRace.eventDate}</span>
            </div>
          )}
        </div>

        <div className="race-picker">
          <RacePicker
            seasons={seasons}
            selectedYear={selectedYear}
            selectedEvent={selectedEvent}
            events={events}
            onSelectYear={setSelectedYear}
            onSelectEvent={setSelectedEvent}
          />
          {currentRaces && (
            <div className="race-jumps">
              {currentRaces.upcoming && (
                <button className="jump-btn" onClick={() => jumpTo(currentRaces.upcoming)}>
                  Jump to upcoming
                </button>
              )}
              {currentRaces.completed && (
                <button className="jump-btn" onClick={() => jumpTo(currentRaces.completed)}>
                  Jump to last completed
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="view-tabs">
        <button className={`view-tab ${view === 'predictions' ? 'active' : ''}`} onClick={() => setView('predictions')}>
          Predictions
        </button>
        {isPastRace && (
          <button
            className={`view-tab ${view === 'replay' ? 'active' : ''}`}
            onClick={() => setView('replay')}
          >
            Replay (real telemetry)
          </button>
        )}
        <button className={`view-tab ${view === 'drivers' ? 'active' : ''}`} onClick={() => setView('drivers')}>
          Drivers
        </button>
        <button className={`view-tab ${view === 'constructors' ? 'active' : ''}`} onClick={() => setView('constructors')}>
          Constructors
        </button>
        <button className={`view-tab ${view === 'backtest' ? 'active' : ''}`} onClick={() => setView('backtest')}>
          Backtest
        </button>
        <button className={`view-tab ${view === 'calendar' ? 'active' : ''}`} onClick={() => setView('calendar')}>
          Calendar
        </button>
      </div>

      {error && <div className="banner error">{error}</div>}
      <JobBanner job={job} />

      {view === 'predictions' && (
        predictions ? (
          <div className={`panels ${predictionsStale ? 'stale' : ''}`}>
            {isPastRace && (
              <div className="actual-results-banner">
                {resultsByDriver ? (
                  <>
                    <span>Actual result vs. prediction:</span>
                    <span className="legend-item"><span className="legend-swatch actual-hit" />exact</span>
                    <span className="legend-item"><span className="legend-swatch actual-near" />within 2</span>
                    <span className="legend-item"><span className="legend-swatch" />further off</span>
                  </>
                ) : resultsKey === raceKey && !job ? (
                  <button className="jump-btn" onClick={() => fetchResultsAndBacktest(selectedRace)}>
                    Fetch actual results for this race
                  </button>
                ) : null}
              </div>
            )}
            <PredictionPanel title="Predicted Grid Order" sub="Pole model" rows={predictions.grid}
              rankKey="predictedGridPosition" probKey="poleProbability"
              results={resultsByDriver} actualKey="gridPosition" actualLabel="Actual Grid" />
            <PredictionPanel title="Win Probability" sub="Race model" rows={predictions.win}
              rankKey="winRank" probKey="probability"
              results={resultsByDriver} actualKey="finishPosition" actualLabel="Actual Finish" />
            <PredictionPanel title="Podium Probability" sub="Podium model" rows={predictions.podium}
              rankKey="podiumRank" probKey="probability"
              results={resultsByDriver} actualKey="finishPosition" actualLabel="Actual Finish" />
          </div>
        ) : !job && !error && (
          <div className="empty-state">Loading predictions...</div>
        )
      )}

      {view === 'replay' && (
        replay ? (
          <div className={replayStale ? 'stale' : ''}>
            <ReplayView replay={replay} />
          </div>
        ) : !job && !error && (
          <div className="empty-state">Loading replay...</div>
        )
      )}

      {view === 'drivers' && (
        seasonStats ? (
          <div className={statsStale ? 'stale' : ''}>
            <DriverStatsTable rows={seasonStats} year={selectedYear} />
          </div>
        ) : !job && !error && (
          <div className="empty-state">Loading driver stats...</div>
        )
      )}

      {view === 'constructors' && (
        seasonStats ? (
          <div className={statsStale ? 'stale' : ''}>
            <ConstructorsStandingsTable rows={seasonStats} year={selectedYear} />
          </div>
        ) : !job && !error && (
          <div className="empty-state">Loading constructors standings...</div>
        )
      )}

      {view === 'backtest' && selectedRace && (
        <BacktestPanel
          raceBacktest={backtestKey === raceKey ? raceBacktest : null}
          seasonBacktest={backtestKey === raceKey ? seasonBacktest : null}
          allTimeBacktest={backtestKey === raceKey ? allTimeBacktest : null}
          canFetchResults={isPastRace}
          onFetchResults={() => fetchResultsAndBacktest(selectedRace)}
          onBackfill={() => runBackfill(selectedYear)}
          backfillDisabled={!!job}
        />
      )}

      {view === 'calendar' && (
        <CalendarView
          year={selectedYear}
          events={events}
          selectedEvent={selectedEvent}
          onSelect={(e) => { setSelectedEvent(e.event); setView('predictions') }}
        />
      )}

      <footer>
        F1 Prediction App &middot; LightGBM learning-to-rank + Plackett-Luce, time-based split, trained through 2024, tested on 2025-2026
      </footer>
    </div>
  )
}
