"""Workbench tool jobs use the research engines, publish complete runs and preserve inputs."""

import base64
import json
import time

import pytest

from f1_strategy_optimizer.workbench import Workbench
from f1_strategy_optimizer.workbench_tools import SAMPLES, run_tool


def wait_job(app, submitted):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        job = app.job(submitted["id"])
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    pytest.fail("Tool job did not finish")


def test_publish_reopen_and_download_with_original_coverage(tmp_path):
    app = Workbench(results_dir=tmp_path)
    job = wait_job(app, app.start_tool({"tool": "audit", "input": {}}))
    assert job["status"] == "succeeded", job
    reopened = Workbench(results_dir=tmp_path)
    assert reopened.saved_runs() == [job["run"]]
    result = json.loads(reopened.artifact(job["id"], "result.json").read_bytes())
    assert (result["fixed_slots"], result["scored_slots"]) == (60, 37)
    assert "predictions.json" in job["run"]["files"]
    for key, name in [(job["id"], "../result.json"), (job["id"], "run.json"), ("..", "x")]:
        with pytest.raises(ValueError):
            reopened.artifact(key, name)


@pytest.mark.parametrize(
    "timeout,operation,status",
    [
        (0.001, "audit", "timed_out"),
        (30, "record", "failed"),
    ],
)
def test_unfinished_tool_output_never_becomes_a_saved_run(tmp_path, timeout, operation, status):
    app = Workbench(results_dir=tmp_path, timeout=timeout)
    job = wait_job(app, app.start_tool({"tool": operation, "input": {}}))
    assert job["status"] == status
    assert list(tmp_path.iterdir()) == []


def test_import_raw_bytes_and_replay_receipt(tmp_path):
    raw = b'{"demo":1}\r\n\xff\n'
    capture = dict(
        messages_base64=base64.b64encode(raw).decode(),
        stream="laps",
        source="test",
        session_id="test",
        collector_id="local",
        required_streams=["laps"],
    )
    saved = tmp_path / "capture"
    initial = run_tool("capture", capture, saved, {})
    log = (saved / "messages.jsonl").read_bytes()
    messages = [
        base64.b64decode(r["raw_base64"])
        for r in map(json.loads, log.splitlines())
        if r["type"] == "message"
    ]
    assert b"".join(messages) == raw
    replay = dict(
        messages_base64=base64.b64encode(log).decode(),
        required_streams=["laps"],
        receipt=json.loads((saved / "messages.jsonl.receipt.json").read_bytes()),
    )
    assert run_tool("log", replay, tmp_path / "replay", {}) == initial
    replay["receipt"]["file_sha256"] = "wrong"
    with pytest.raises(ValueError):
        run_tool("log", replay, tmp_path / "tampered", {})


def test_samples_match_source_examples():
    from pathlib import Path

    examples = Path(__file__).resolve().parents[1] / "examples"
    samples = json.loads(SAMPLES.read_bytes())
    for key in (
        "competition",
        "competition-joint",
        "competition-resources",
        "replay-synthetic",
        "observation-envelope",
        "bahrain-event-cutoffs",
    ):
        assert samples[key] == json.loads((examples / f"{key}.json").read_bytes())
    assert (
        samples["development-prior"]
        == json.loads((examples / "action-model-final-reservation.json").read_bytes())["prior"]
    )


def test_v3_pace_seeds_the_same_field_and_matches_the_forecast():
    app = Workbench()
    case = next(iter(app.cases))
    model = "field_pace_v3"
    baseline = app.assumptions(case, "leclerc")
    variant = app.assumptions(case, "leclerc", model=model)
    assert baseline["model_subset"]["drivers"] == variant["model_subset"]["drivers"]
    assert model in variant["planning"]["source"]
    forecasts = {r["driver_id"]: r for r in app.forecast(case, model=model)["drivers"]}
    planning = variant["planning"]
    for car in planning["state"]["cars"]:
        pace = forecasts[car["driver"]]["predicted_lap_seconds"]
        if pace is None:
            assert car["base_lap_time"] is None
        else:
            curve = planning["tyres"][car["compound"]]
            assert car["base_lap_time"] == pytest.approx(
                pace
                - curve["base_time"]
                - curve["degradation"] * car["tyre_age"]
                + planning["physics"]["reference_lap_time"]
            )


def test_browser_round_trip_preserves_hash_sensitive_numeric_literals(tmp_path):
    app = Workbench()
    case = next(iter(app.cases))
    exported = app.export_horizon({"case": case, "driver": "leclerc"})
    wire = json.dumps({"record_text": json.dumps(exported)})
    replay = run_tool("record", json.loads(wire), tmp_path, {})
    assert replay["record_sha256"] == exported["record_sha256"]
    assert replay["status"] == "exact_match"
