import axios from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

const client = axios.create({ baseURL: API_BASE_URL })

const enc = (event) => encodeURIComponent(event)

// Turn any request failure into something safe and kind to show users -
// never raw Axios text, library names or status codes. `variant` picks the
// look (info = nothing wrong, just not here yet; error = something broke) and
// `retryable` says whether a "Try again" button can actually help.
export function describeError(e) {
  const status = e?.response?.status
  if (status === 403) {
    return { variant: 'info', title: 'Not published yet', retryable: false,
             message: "This data hasn't been published yet. Check back after the next update." }
  }
  if (status === 404) {
    return { variant: 'info', title: 'Nothing here yet', retryable: false,
             message: "We don't have data for that yet." }
  }
  if (status === 429) {
    return { variant: 'info', title: 'Easy there', retryable: true,
             message: 'Too many requests right now. Please wait a minute and try again.' }
  }
  if (status >= 500) {
    return { variant: 'error', title: 'Something went wrong on our end', retryable: true,
             message: 'The server ran into a problem. Please try again in a moment.' }
  }
  if (e?.code === 'ERR_NETWORK' || e?.code === 'ECONNABORTED' || !e?.response) {
    return { variant: 'error', title: "Can't reach the server", retryable: true,
             message: "Couldn't reach the server. Check your connection and try again." }
  }
  return { variant: 'error', title: 'Something went wrong', retryable: true,
           message: 'Something went wrong. Please try again.' }
}

export const friendlyError = (e) => describeError(e).message

export const getCurrentRaces = () => client.get('/races/current').then(r => r.data)

export const getSeasons = () => client.get('/races/seasons').then(r => r.data)

export const getEvents = (year) => client.get(`/races/${year}`).then(r => r.data)

export const getPredictions = (year, event) =>
  client.get(`/predictions/${year}/${enc(event)}`).then(r => r.data)

export const refreshPredictions = (year, event) =>
  client.post(`/predictions/${year}/${enc(event)}/refresh`).then(r => r.data)

export const getReplay = (year, event) =>
  client.get(`/replay/${year}/${enc(event)}`).then(r => r.data)

export const buildReplay = (year, event) =>
  client.post(`/replay/${year}/${enc(event)}/build`).then(r => r.data)

export const getJob = (jobId) => client.get(`/jobs/${jobId}`).then(r => r.data)

export const getSeasonStats = (year) => client.get(`/stats/${year}`).then(r => r.data)

export const refreshSeasonStats = (year) => client.post(`/stats/${year}/refresh`).then(r => r.data)

export const getResults = (year, event) =>
  client.get(`/races/${year}/${enc(event)}/results`).then(r => r.data)

export const refreshResults = (year, event) =>
  client.post(`/races/${year}/${enc(event)}/results/refresh`).then(r => r.data)

export const getRaceBacktest = (year, event) =>
  client.get(`/backtest/${year}/${enc(event)}`).then(r => r.data)

export const getSeasonBacktest = (year) => client.get(`/backtest/${year}`).then(r => r.data)

export const getAllTimeBacktest = () => client.get('/backtest').then(r => r.data)

export const backfillSeason = (year) => client.post(`/backtest/${year}/backfill`).then(r => r.data)
