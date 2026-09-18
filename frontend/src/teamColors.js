// Mirrors backend/team_colors.py's fallback table so the frontend doesn't
// need a round-trip just to color a swatch.
const FALLBACK_COLORS = {
  'Red Bull': '#0600EF',
  'Ferrari': '#DC0000',
  'Mercedes': '#00D2BE',
  'McLaren': '#FF8700',
  'Alpine': '#0090FF',
  'Renault': '#0090FF',
  'Aston Martin': '#006F62',
  'Alpha Tauri': '#2B4562',
  'AlphaTauri': '#2B4562',
  'RB': '#6692FF',
  'Alfa Romeo': '#900000',
  'Kick Sauber': '#52E252',
  'Williams': '#005AFF',
  'Haas': '#B6BABD',
}

export function getTeamColor(team) {
  if (!team) return '#8B929C'
  for (const key of Object.keys(FALLBACK_COLORS)) {
    if (team.includes(key)) return FALLBACK_COLORS[key]
  }
  return '#8B929C'
}
