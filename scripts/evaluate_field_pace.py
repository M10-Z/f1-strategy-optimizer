"""Paired v1/v3 full-lap backtest on fixed OpenF1 race sessions and cutoffs."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

from f1_strategy_optimizer.artifacts import write_json
from f1_strategy_optimizer.development_audit import _metrics
from f1_strategy_optimizer.event_replay import digest, dt, evaluate_frozen, freeze_decision
from f1_strategy_optimizer.field_pace import field_pace
from f1_strategy_optimizer.freshness_evaluation import event_end_proxy
from f1_strategy_optimizer.prefix_quality import assess_prefix, make_context

SESSIONS = {"development": (7953, 9523, 9558, 9590), "holdout": (7779, 7787, 9173)}
TABLES = ("session", "drivers", "laps", "weather", "race_control", "stints")


def load_session(directory, key):
    archive, hashes = {}, {}
    for name in TABLES:
        raw = (directory / str(key) / f"{name}.json").read_bytes()
        hashes[name] = hashlib.sha256(raw).hexdigest()
        archive[name] = json.loads(raw)
        rows = [archive[name]] if name == "session" else archive[name]
        if not rows or any(r["session_key"] != key for r in rows):
            raise ValueError(f"Missing or mismatched {name} for session {key}")
    archive["drivers"] = [
        {
            "driver_number": d["driver_number"],
            "id": str(d["driver_number"]),
            "name": d["full_name"],
            "team": d["team_name"],
        }
        for d in archive["drivers"]
    ]
    if len({d["id"] for d in archive["drivers"]}) != len(archive["drivers"]):
        raise ValueError("Duplicate driver in registered field")
    # A lap without a timestamp cannot establish a visible start or a future target.
    missing_starts = sum(not r["date_start"] for r in archive["laps"])
    archive["laps"] = [r for r in archive["laps"] if r["date_start"]]
    return archive, hashes, missing_starts


def predictions(archive):
    frozen_cases, rows = [], []
    start = dt(archive["session"]["date_start"])
    for offset in range(600, 7201, 300):
        frozen = freeze_decision(archive, (start + timedelta(seconds=offset)).isoformat())
        quality = assess_prefix(frozen, make_context(archive, frozen))
        estimates = field_pace(frozen, quality)
        case_rows = []
        for driver, estimate in estimates.items():
            base = quality["drivers"][driver]["candidate"]
            if base["target_lap"] != estimate["target_lap"] or (
                (base["value_seconds"] is None) != (estimate["value_seconds"] is None)
            ):
                raise ValueError("Candidate changed target or coverage")
            case_rows.append(
                {
                    "driver": driver,
                    "target": base["target_lap"],
                    "cutoff": frozen["cutoff"],
                    "v1": base["value_seconds"],
                    "v3": estimate["value_seconds"],
                    "prefix_sha256": frozen["decision_sha256"],
                }
            )
        frozen_cases.append(frozen)
        rows.append(case_rows)
    return frozen_cases, rows


def score(archive, frozen_cases, forecasts):
    end = event_end_proxy(archive)
    if end is None:
        raise ValueError("No observed event end")
    rows = []
    for frozen, case_rows in zip(frozen_cases, forecasts, strict=True):
        observed = {r["driver_id"]: r["lap"] for r in evaluate_frozen(frozen, archive)["drivers"]}
        for row in case_rows:
            lap = observed[row["driver"]]
            if dt(row["cutoff"]) > dt(end):
                category = "post_event"
            elif lap["reason"]:
                category = lap["reason"]
            elif row["v1"] is None:
                category = "abstained"
            elif row["target"] != lap["target_lap"] or dt(lap["start_at"]) <= dt(row["cutoff"]):
                raise ValueError("Outcome violates the frozen target boundary")
            else:
                category = "scored"
            rows.append(
                {
                    **row,
                    "category": category,
                    "actual": lap.get("actual") if category == "scored" else None,
                }
            )
    return rows


def summarize(rows):
    counts = Counter(r["category"] for r in rows)
    result = {
        "fixed_slots": len(rows),
        "applicable_slots": len(rows) - counts["post_event"],
        "categories": counts,
    }
    for model in ("v1", "v3"):
        result[model] = _metrics(
            [abs(r["actual"] - r[model]) for r in rows if r["category"] == "scored"]
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partition", choices=SESSIONS, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    pending, inputs = {}, {}
    for key in SESSIONS[args.partition]:
        archive, hashes, missing = load_session(args.data, key)
        cases, forecasts = predictions(archive)
        write_json(args.output / f"{key}-forecasts.json", forecasts)
        inputs[key] = {
            "source_sha256": hashes,
            "missing_lap_starts": missing,
            "forecasts_sha256": digest(forecasts),
        }
        pending[key] = (archive, cases, forecasts)
    write_json(args.output / "receipt.json", inputs)
    totals, results = [], {}
    for key, batch in pending.items():
        rows = score(*batch)
        write_json(args.output / f"{key}-scores.json", rows)
        totals.extend(rows)
        results[key] = summarize(rows)
    report = {"partition": args.partition, "sessions": results, "pooled": summarize(totals)}
    write_json(args.output / "summary.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
