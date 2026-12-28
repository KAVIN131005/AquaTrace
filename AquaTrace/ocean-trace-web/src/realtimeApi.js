/**
 * Typed frontend client for /api/realtime endpoints.
 * Preserves full structured API error diagnostics (service, stage, status_code, error)
 * so the UI always displays exactly which external API failed and why.
 */
import { API_BASE } from './store'

export class RealtimeError extends Error {
  constructor(payload, httpStatus) {
    super(payload?.error || payload?.detail || `HTTP ${httpStatus}`)
    this.name = 'RealtimeError'
    this.service = payload?.service || 'realtime_api'
    this.stage = payload?.stage || 'request'
    this.statusCode = payload?.status_code || httpStatus
    this.upstreamStatus = payload?.upstream_status ?? null
    this.errors = Array.isArray(payload?.errors) ? payload.errors : []
    this.timestamp = payload?.timestamp || new Date().toISOString()
    this.raw = payload
  }
}

async function callJson(path, options = {}) {
  const res = await fetch(`${API_BASE}/api/realtime${path}`, {
    cache: 'no-store',
    credentials: 'include',
    ...options,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok || data.ok === false) {
    throw new RealtimeError(data, res.status)
  }
  return data
}

export const realtimeApi = {
  health: () => callJson('/health'),

  searchSatellite: (payload) =>
    callJson('/satellite/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  detectSatellite: (payload) =>
    callJson('/satellite/detect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  detectUpload: (file, threshold, bboxStr) => {
    const form = new FormData()
    form.append('file', file)
    if (threshold !== null && threshold !== undefined && threshold !== '') {
      form.append('threshold', String(threshold))
    }
    if (bboxStr && bboxStr.trim()) {
      form.append('bbox', bboxStr.trim())
    }
    return callJson('/upload/detect', { method: 'POST', body: form })
  },

  vesselsSnapshot: ([west, south, east, north], mmsi = '') => {
    const params = new URLSearchParams({
      west: String(west),
      south: String(south),
      east: String(east),
      north: String(north),
    })
    if (mmsi.trim()) params.set('mmsi', mmsi.trim())
    return callJson(`/vessels?${params.toString()}`)
  },

  vesselsWebSocketUrl: ([west, south, east, north]) => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = API_BASE
      ? new URL(API_BASE).host
      : window.location.host
    const params = new URLSearchParams({
      west: String(west),
      south: String(south),
      east: String(east),
      north: String(north),
    })
    return `${proto}//${host}/api/realtime/ws/vessels?${params.toString()}`
  },

  environment: (payload) =>
    callJson('/environment', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  drift: (payload) =>
    callJson('/drift', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  gfwVesselSearch: (q, limit = 10) => {
    const params = new URLSearchParams({ q, limit: String(limit) })
    return callJson(`/gfw/vessel?${params.toString()}`)
  },

  gfwEvents: (payload) =>
    callJson('/gfw/events', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  attribution: (payload) =>
    callJson('/attribution', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  saveLiveCase: (payload) =>
    callJson('/cases/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  globalSlicks: (paramsObj = {}) => {
    const params = new URLSearchParams()
    if (paramsObj.start_date) params.set('start_date', paramsObj.start_date)
    if (paramsObj.end_date) params.set('end_date', paramsObj.end_date)
    if (paramsObj.min_confidence != null) params.set('min_confidence', String(paramsObj.min_confidence))
    if (paramsObj.min_area_km2 != null) params.set('min_area_km2', String(paramsObj.min_area_km2))
    const qs = params.toString()
    return callJson(`/global/slicks${qs ? '?' + qs : ''}`)
  },

  globalCorridors: (startDate, endDate) => {
    const params = new URLSearchParams()
    if (startDate) params.set('start_date', startDate)
    if (endDate) params.set('end_date', endDate)
    const qs = params.toString()
    return callJson(`/global/corridors${qs ? '?' + qs : ''}`)
  },

  scanViewport: (payload) =>
    callJson('/viewport/scan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  ceruleanGlobal: (paramsObj = {}) => {
    const params = new URLSearchParams()
    if (paramsObj.start_date) params.set('start_date', paramsObj.start_date)
    if (paramsObj.end_date) params.set('end_date', paramsObj.end_date)
    if (paramsObj.min_confidence != null) params.set('min_confidence', String(paramsObj.min_confidence))
    if (paramsObj.min_area_km2 != null) params.set('min_area_km2', String(paramsObj.min_area_km2))
    if (paramsObj.limit != null) params.set('limit', String(paramsObj.limit))
    const qs = params.toString()
    return callJson(`/global/cerulean${qs ? '?' + qs : ''}`)
  },

  sarVessels: (payload) =>
    callJson('/sar/vessels', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  impact: (payload) =>
    callJson('/impact', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  compareSatellite: (payload) =>
    callJson('/satellite/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  overview: () => callJson('/overview'),
}
