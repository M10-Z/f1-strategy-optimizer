"""Pace estimates from a driver's recent laps and concurrent same-compound trends."""

import statistics
from collections import defaultdict

MODEL_ID = "field_pace_v3"


def _consensus(slopes):
    """Use only the change supported by at least three quarters of the peers."""
    if len(slopes) < 4:
        return 0.0
    ordered = sorted(slopes)
    # Discard the outer quarter. If the remaining slopes straddle zero, abstain
    # from extrapolating a field trend in either direction.
    trim = len(ordered) // 4
    low, high = ordered[trim], ordered[-1 - trim]
    return min(0.5, max(0.0, low)) + max(-0.5, min(0.0, high))


def field_pace(frozen, quality):
    """Reuse the verified v1 segments, fixed targets and abstention rules."""
    samples = {}
    trends = defaultdict(dict)
    cars = frozen["state"]["cars"]
    for car in cars:
        driver = car["id"]
        candidate = quality["drivers"][driver]["candidate"]
        if candidate["value_seconds"] is None:
            continue
        numbers = set(candidate["sample_laps"])
        laps = [r for r in car["completed_lap_history"] if r["lap_number"] in numbers]
        samples[driver] = laps
        first, last = laps[0], laps[-1]
        span = last["lap_number"] - first["lap_number"]
        compound = car["compound"]["value"]
        if compound and span == len(laps) - 1:
            trends[compound][driver] = (last["lap_duration"] - first["lap_duration"]) / span

    estimates = {}
    for car in cars:
        driver = car["id"]
        candidate = quality["drivers"][driver]["candidate"]
        if driver not in samples:
            estimates[driver] = {**candidate, "method": MODEL_ID}
            continue
        peers = {d: s for d, s in trends[car["compound"]["value"]].items() if d != driver}
        slope = _consensus(peers.values())
        projected = [
            lap["lap_duration"] + slope * min(candidate["target_lap"] - lap["lap_number"], 6)
            for lap in samples[driver]
        ]
        # Give the latest clean lap more weight, while retaining a robust pace reference.
        estimates[driver] = {
            **candidate,
            "method": MODEL_ID,
            "value_seconds": max(0.001, (statistics.median(projected) + projected[-1]) / 2),
            "trend_seconds_per_lap": slope,
            "peer_driver_ids": sorted(peers),
        }
    return estimates
