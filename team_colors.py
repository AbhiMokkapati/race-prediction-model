import fastf1.plotting

_FALLBACK_COLORS = {
    'Red Bull': '#0600EF',
    'Ferrari': '#DC0000',
    'Mercedes': '#00D2BE',
    'McLaren': '#FF8700',
    'Alpine': '#0090FF',
    'Renault': '#0090FF',
    'Aston Martin': '#006F62',
    'Alpha Tauri': '#2B4562',
    'AlphaTauri': '#2B4562',
    'Alfa Romeo': '#900000',
    'Williams': '#005AFF',
    'Haas': '#FFFFFF',
}

def get_team_color(team_name):
    """Get a team's brand color, falling back to a known-team lookup and
    finally a neutral gray for unrecognized teams."""
    try:
        return fastf1.plotting.team_color(team_name)
    except Exception:
        for key, color in _FALLBACK_COLORS.items():
            if key in team_name:
                return color
        return '#333333'
