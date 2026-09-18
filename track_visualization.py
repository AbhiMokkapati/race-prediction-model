import fastf1
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter

from config import CACHE_DIR, ANALYSIS_YEARS, RANDOM_STATE
from team_colors import get_team_color
from data_collection import _load_session

fastf1.Cache.enable_cache(CACHE_DIR)

# Meters between adjacent starting grid slots, and how much the pace spread
# between predicted front-runners and back-markers grows over the race.
GRID_SLOT_GAP_M = 8.0
SPREAD_STRENGTH = 0.5
JITTER_STD_M = 3.0
FRAMES_PER_LAP = 8


def get_track_layout(circuit_name, search_years=None):
    """
    Derive a circuit's track shape (X/Y polyline) from a past session's
    fastest-lap telemetry, since no telemetry exists for a race that hasn't
    been run yet.

    Returns:
        dict: track_xy (Nx2 array), cum_distance (N array, meters along lap),
            track_length (meters), total_laps (int, from the reference race),
            reference_year, event_name
    """
    if search_years is None:
        search_years = sorted(ANALYSIS_YEARS, reverse=True)

    for year in search_years:
        try:
            schedule = fastf1.get_event_schedule(year)
            circuit_col = 'CircuitName' if 'CircuitName' in schedule.columns else 'EventName'
            circuit_events = schedule[schedule[circuit_col] == circuit_name]
            if circuit_events.empty:
                continue

            event_name = circuit_events.iloc[0]['EventName']
            session = _load_session(year, event_name, 'R')

            fastest_lap = session.laps.pick_fastest()
            telemetry = fastest_lap.get_telemetry()
            if telemetry is None or telemetry.empty:
                continue

            circuit_info = session.get_circuit_info()
            rotation_rad = np.deg2rad(circuit_info.rotation)
            rot_matrix = np.array([
                [np.cos(rotation_rad), -np.sin(rotation_rad)],
                [np.sin(rotation_rad), np.cos(rotation_rad)],
            ])
            xy = telemetry[['X', 'Y']].to_numpy()
            track_xy = xy @ rot_matrix.T

            cum_distance = telemetry['Distance'].to_numpy()
            total_laps = int(session.laps['LapNumber'].max())

            return {
                'track_xy': track_xy,
                'cum_distance': cum_distance,
                'track_length': float(cum_distance.max()),
                'total_laps': total_laps,
                'reference_year': year,
                'event_name': event_name,
            }
        except Exception as e:
            print(f"Could not load track layout for {circuit_name} in {year}: {e}")
            continue

    raise ValueError(f"Could not determine a track layout for '{circuit_name}' "
                      f"from any of {search_years}")


def simulate_lap_positions(predictions, track_layout, num_laps=None, random_state=RANDOM_STATE):
    """
    Synthesize per-frame on-track X/Y positions for each driver over the
    course of a simulated race. This is NOT real telemetry - the race hasn't
    happened - it's a deterministic-but-randomized simulation driven by grid
    position and the model's predicted win probability, that resolves toward
    the predicted finishing order as the race progresses.

    Returns:
        dict: num_frames, lap_progress (num_frames array of fractional laps
            completed), positions {driver: (num_frames, 2) X/Y array}
    """
    predictions = predictions.reset_index(drop=True)
    n_drivers = len(predictions)
    num_laps = num_laps or track_layout['total_laps']
    track_length = track_layout['track_length']
    track_xy = track_layout['track_xy']
    cum_distance = track_layout['cum_distance']

    rng = np.random.default_rng(random_state)

    # Better predicted rank -> higher effective pace (covers more track per lap)
    predicted_rank = predictions['WinProbability'].rank(ascending=False, method='first')
    pace_factor = 1.0 + (n_drivers - predicted_rank) / n_drivers * 0.05

    grid_rank = predictions['GridPosition'].rank(method='first')
    grid_offset = (grid_rank - 1) * GRID_SLOT_GAP_M

    n_frames = num_laps * FRAMES_PER_LAP + 1
    t = np.linspace(0, num_laps, n_frames)  # fractional laps completed per frame

    positions = {}
    for i, row in predictions.iterrows():
        driver = row['Driver']

        # Pace spread grows over the race so faster-predicted drivers pull away
        progress = t + SPREAD_STRENGTH * (t ** 2) / (2 * num_laps)
        base_distance = track_length * pace_factor.iloc[i] * progress - grid_offset.iloc[i]

        # Smooth random walk for visual "battling", damped out as the race resolves
        jitter_steps = rng.normal(0, JITTER_STD_M, size=n_frames) * (1 - t / num_laps)
        jitter = np.cumsum(jitter_steps) - np.cumsum(jitter_steps)[0]

        driver_distance = np.clip(base_distance + jitter, 0, None)
        on_track_distance = driver_distance % track_length

        x = np.interp(on_track_distance, cum_distance, track_xy[:, 0])
        y = np.interp(on_track_distance, cum_distance, track_xy[:, 1])
        positions[driver] = np.column_stack([x, y])

    return {'num_frames': n_frames, 'lap_progress': t, 'positions': positions}


def animate_race(circuit_name, year, predictions, num_laps=None, save_path=None,
                  random_state=RANDOM_STATE):
    """
    Render a simulated lap-by-lap race animation on the circuit's real track
    shape, colored by team and sized/ordered by the model's predictions.

    Returns:
        str: path the animation was saved to
    """
    track_layout = get_track_layout(circuit_name)
    sim = simulate_lap_positions(predictions, track_layout, num_laps=num_laps,
                                  random_state=random_state)

    predictions = predictions.reset_index(drop=True)
    track_xy = track_layout['track_xy']

    fig, ax = plt.subplots(figsize=(10, 8))
    ax.plot(track_xy[:, 0], track_xy[:, 1], color='#555555', linewidth=6,
             solid_capstyle='round', zorder=1)
    ax.set_aspect('equal')
    ax.axis('off')
    ax.set_title(
        f"{circuit_name} {year} - Simulated Race Progression (Predicted)",
        fontsize=13
    )

    scatters = {}
    labels = {}
    for _, row in predictions.iterrows():
        driver = row['Driver']
        color = get_team_color(row['Team'])
        start_xy = sim['positions'][driver][0]
        scatters[driver] = ax.scatter([start_xy[0]], [start_xy[1]], color=color,
                                       edgecolor='black', linewidth=0.5, s=90, zorder=3)
        labels[driver] = ax.text(start_xy[0], start_xy[1], driver, fontsize=7,
                                  ha='center', va='bottom', zorder=4)

    lap_text = ax.text(0.02, 0.02, '', transform=ax.transAxes, fontsize=10)

    def update(frame_idx):
        artists = []
        for driver, scatter in scatters.items():
            xy = sim['positions'][driver][frame_idx]
            scatter.set_offsets([xy])
            labels[driver].set_position((xy[0], xy[1]))
            artists.append(scatter)
            artists.append(labels[driver])
        lap_text.set_text(f"Lap {sim['lap_progress'][frame_idx]:.1f} / {num_laps or track_layout['total_laps']}")
        artists.append(lap_text)
        return artists

    anim = FuncAnimation(fig, update, frames=sim['num_frames'], interval=50, blit=True)

    save_path = save_path or f"{circuit_name.replace(' ', '_')}_{year}_race_animation.gif"
    anim.save(save_path, writer=PillowWriter(fps=20))
    plt.close(fig)

    return save_path
