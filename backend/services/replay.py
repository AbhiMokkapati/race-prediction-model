"""
Real-telemetry race replay for a COMPLETED race - distinct from
track_visualization.animate_race, which synthesizes positions for a
future/predicted race that hasn't happened (no telemetry exists for that).
Here we pull actual recorded car positions from FastF1 and downsample them
into a frame series the frontend can animate with scrubbing.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import fastf1
from data_collection import _load_session
from team_colors import get_team_color

from .. import db

SAMPLE_HZ = 2  # frames per second of race time; keeps payload size reasonable


def _track_rotation_matrix(session):
    circuit_info = session.get_circuit_info()
    rotation_rad = np.deg2rad(circuit_info.rotation)
    return np.array([
        [np.cos(rotation_rad), -np.sin(rotation_rad)],
        [np.sin(rotation_rad), np.cos(rotation_rad)],
    ])


def build_replay(year, event, progress_cb=None):
    def progress(msg):
        if progress_cb:
            progress_cb(msg)

    progress(f"Loading race session for {event} {year}...")
    session = _load_session(year, event, "R")
    rot_matrix = _track_rotation_matrix(session)

    total_laps = int(session.laps["LapNumber"].max())

    # Track outline: one clean lap (the fastest), not a driver's whole-session
    # telemetry - the latter includes pit lane entry/exit, the formation lap,
    # and every lap's small line variations all overlapping as extra lines.
    # Matches track_visualization.get_track_layout's approach, reusing the
    # session already loaded here instead of searching other years (this
    # session IS the race being replayed).
    fastest_lap = session.laps.pick_fastest()
    fastest_telemetry = fastest_lap.get_telemetry()
    track_xy = fastest_telemetry[["X", "Y"]].to_numpy() @ rot_matrix.T

    progress("Extracting per-driver telemetry...")
    # First pass: pull raw telemetry per driver and find the actual live-race
    # window (first car's first datapoint to last car's last datapoint).
    # SessionTime is measured from session open, which includes grid
    # formalities/formation lap - often 30-60+ minutes before lights-out - so
    # deriving the frame range from the session's own Time column (rather
    # than from where telemetry actually starts) would leave a long dead
    # zone at the start of the replay.
    raw = {}
    global_t_min, global_t_max = None, None

    for drv_number in session.drivers:
        driver_laps = session.laps.pick_drivers(drv_number)
        if driver_laps.empty:
            continue
        code = driver_laps.iloc[0]["Driver"]
        team = driver_laps.iloc[0]["Team"]

        try:
            telemetry = driver_laps.get_telemetry()
        except Exception:
            continue
        if telemetry is None or telemetry.empty:
            continue

        t = telemetry["SessionTime"].dt.total_seconds().to_numpy()
        xy = telemetry[["X", "Y"]].to_numpy() @ rot_matrix.T

        raw[code] = {"t": t, "xy": xy, "team": team}
        global_t_min = t.min() if global_t_min is None else min(global_t_min, t.min())
        global_t_max = t.max() if global_t_max is None else max(global_t_max, t.max())

    if not raw:
        raise ValueError(f"No telemetry available for {event} {year}")

    n_frames = int((global_t_max - global_t_min) * SAMPLE_HZ) + 1
    frame_times = np.linspace(global_t_min, global_t_max, n_frames)

    progress("Interpolating car positions onto a common timeline...")
    drivers_meta = []
    positions = {}

    for code, d in raw.items():
        t, xy = d["t"], d["xy"]

        # Interpolate onto the common frame grid; outside this driver's own
        # recorded time range (e.g. before their first lap, after a
        # retirement) leave as None so the frontend can hide them rather
        # than showing a frozen/incorrect position.
        t_min, t_max = t.min(), t.max()
        in_range = (frame_times >= t_min) & (frame_times <= t_max)
        x_interp = np.full(n_frames, np.nan)
        y_interp = np.full(n_frames, np.nan)
        x_interp[in_range] = np.interp(frame_times[in_range], t, xy[:, 0])
        y_interp[in_range] = np.interp(frame_times[in_range], t, xy[:, 1])

        positions[code] = [
            None if np.isnan(x) else [round(float(x), 1), round(float(y), 1)]
            for x, y in zip(x_interp, y_interp)
        ]
        drivers_meta.append({"code": code, "team": d["team"], "color": get_team_color(d["team"])})

    progress("Building replay payload...")
    # Frame times are shifted to start at 0 (replay-relative), not
    # session-relative, so the frontend's "0:00" is the actual first
    # on-track action rather than session open.
    frame_times = frame_times - global_t_min
    payload = {
        "trackXY": [[round(float(x), 1), round(float(y), 1)] for x, y in track_xy],
        "frameTimes": [round(float(ft), 2) for ft in frame_times],
        "totalLaps": total_laps,
        "drivers": drivers_meta,
        "positions": positions,
    }

    db.save_replay(year, event, payload)
    progress("Done.")
    return payload


def get_cached_replay(year, event):
    cached = db.get_replay(year, event)
    return cached["data"] if cached else None
