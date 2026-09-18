import axios from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

const client = axios.create({ baseURL: API_BASE_URL })

const enc = (event) => encodeURIComponent(event)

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
