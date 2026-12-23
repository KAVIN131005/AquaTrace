// Fictional UI scenario for presentations. Never used by the inference API.
export const simulatedCase = {
  case_id: 'SIM-DEMO-001',
  case_name: 'Simulated Gulf Spill Scenario',
  region: 'Gulf of Mexico · simulated',
  mode: 'simulated_demo',
  demo_label: 'SIMULATED ONLY',
  detection: {
    area_sq_km: 12.4,
    perimeter_km: 34.2,
    centroid: '28.7000°N, 90.4000°W',
    shape: 'Illustrative elongated slick',
    positive_pixel_fraction: 0.031
  },
  drift: {
    origin: '28.6200°N, 90.5200°W',
    release_window: '07:00–10:00 UTC (simulated)',
    wind: '3.7 m/s SSE (simulated)',
    current: '0.30 m/s East (simulated)',
    waves: '1.2 m SSE swell (simulated)'
  },
  vessels: [
    { name: 'Demo Vessel Alpha', id: 'SIM-VESSEL-A', score: 74, distance_km: 4.8, track: [[28.77, -90.34], [28.75, -90.36], [28.73, -90.38], [28.71, -90.39]] },
    { name: 'Demo Vessel Bravo', id: 'SIM-VESSEL-B', score: 51, distance_km: 8.2, track: [[28.64, -90.60], [28.65, -90.56], [28.66, -90.52], [28.67, -90.48]] },
    { name: 'Demo Vessel Charlie', id: 'SIM-VESSEL-C', score: 36, distance_km: 11.6, track: [[28.80, -90.47], [28.78, -90.46], [28.76, -90.45], [28.74, -90.44]] }
  ],
  forecast: [[28.70, -90.40], [28.72, -90.38], [28.74, -90.36], [28.76, -90.34]],
  origin: [28.62, -90.52],
  spill: [28.70, -90.40]
}
