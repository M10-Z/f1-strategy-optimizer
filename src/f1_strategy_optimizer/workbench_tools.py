"""File and computation adapters for the local workbench's research jobs."""

import base64
import contextlib
import gzip
import io
import json
import re
import runpy
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from .artifacts import write_json

TOOLS = {
    "single",
    "backtest",
    "driver",
    "race",
    "explore",
    "replay",
    "record",
    "event",
    "pace",
    "audit",
    "observation",
    "capture",
    "log",
    "evidence",
    "action",
}
SAMPLES = Path(__file__).with_name("workbench_data") / "tool-samples.json"


def _cli(main, arguments, expected):
    # The existing entry points write the exact same plots, manifests and reports as the CLI.
    stderr = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
        try:
            status = main(arguments)
        except SystemExit as exc:
            raise ValueError(stderr.getvalue().strip() or str(exc)) from exc
    if status and not expected.is_file():
        raise ValueError(stderr.getvalue().strip() or "计算未完成")
    return json.loads(expected.read_bytes())


def _single(tool, data, output, scratch, cache):
    from .cli import main

    source = data["source"]
    if source not in {"demo", "csv", "cache", "online"}:
        raise ValueError("请选择合成数据、CSV 或 FastF1 数据")
    command = "backtest" if tool == "backtest" else "demo" if source == "demo" else "optimize"
    args = [command, f"--output-dir={output}", f"--cache-dir={cache}"]
    for name in (
        "track",
        "start",
        "end",
        "holdout_year",
        "laps",
        "pit_loss",
        "temp",
        "max_tyre_age",
        "starting_compound",
        "seed",
    ):
        if data.get(name) is not None:
            args.append(f"--{name.replace('_', '-')}={data[name]}")
    if source == "cache":
        args.append("--offline")
    if source == "demo" and tool == "backtest":
        args.append("--synthetic")
    if source == "csv":
        csv = scratch / "laps.csv"
        csv.write_text(data["csv"], encoding="utf-8")
        args.append(f"--csv={csv}")
    for name in ("rules", "scenario", "model_parameters"):
        if data.get(name):
            path = scratch / f"{name}.json"
            write_json(path, data[name])
            args.append(f"--{name.replace('_', '-')}={path}")
    if data.get("compare") and tool == "single":
        args.append("--compare")
    if data.get("allow_partial"):
        args.append("--allow-partial")
    return _cli(main, args, output / ("backtest.json" if tool == "backtest" else "strategy.json"))


def _raw(tool, data, output):
    from .raw_receiver import RawReceiver, inspect_log, to_envelope

    output.mkdir()
    path = output / "messages.jsonl"
    raw = (
        base64.b64decode(data["messages_base64"], validate=True)
        if "messages_base64" in data
        else data["messages"].encode("utf-8")
    )
    if tool == "capture":
        with RawReceiver(
            path,
            source=data["source"],
            session_id=data["session_id"],
            collector_id=data["collector_id"],
            input_kind="local_file_input",
            clock_evidence=data.get("clock_evidence"),
            source_schema_version=data.get("source_schema_version"),
        ) as receiver:
            receiver.connection("connected", reason="local workbench file import")
            for line in io.BytesIO(raw):
                receiver.receive(line, stream=data["stream"])
            receiver.connection("disconnected", reason="local file EOF")
    else:
        path.write_bytes(raw)
        write_json(path.with_suffix(".jsonl.receipt.json"), data["receipt"])
    report = inspect_log(path)
    write_json(
        output / "envelope.json", to_envelope(path, required_streams=data["required_streams"])
    )
    return report


def _archive_input(files, directory):
    """Materialize an uploaded directory only inside this job's temporary directory."""
    for name, value in files.items():
        parts = name.split("/")
        if len(parts) > 4 or any(
            not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]*", p) for p in parts
        ):
            raise ValueError("归档内路径无效")
        path = directory.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(value, validate=True))
    return directory


def _backtest_archive(tool, data, output, settings):
    with TemporaryDirectory() as temp:
        if data.get("files"):
            root = _archive_input(data["files"], Path(temp))
        else:
            configured = settings["archive_root" if tool == "event" else "pace_data"]
            if not configured or not Path(configured).is_dir():
                raise ValueError("请选择完整归档目录，或在服务启动时配置数据目录")
            root = Path(configured)
        if tool == "event":
            from .event_replay import EventTimePolicy, run_archive
            from .event_sources import load_archive

            archive = load_archive(root / "openf1-2023-bahrain", root / "jolpica-2023-bahrain")
            return run_archive(
                archive, data["cutoffs"], output, EventTimePolicy(**data.get("policy", {}))
            )["summary"]
        # Use the same frozen scoring script in both a checkout and the installed wheel.
        script = Path(__file__).resolve().parents[2] / "scripts/evaluate_field_pace.py"
        if not script.is_file():
            script = (
                Path(sysconfig.get_path("data"))
                / "share/f1-strategy-optimizer/evaluate_field_pace.py"
            )
        if data["partition"] not in {"development", "holdout"}:
            raise ValueError("选择开发集或已评分留出集")
        entry = runpy.run_path(str(script))["main"]
        original = sys.argv
        try:
            sys.argv = [
                str(script),
                "--partition",
                data["partition"],
                "--data",
                str(root),
                "--output",
                str(output),
            ]
            with contextlib.redirect_stdout(io.StringIO()):
                entry()
        finally:
            sys.argv = original
        return json.loads((output / "summary.json").read_bytes())


def run_tool(tool, data, output, settings):
    """Run in the job's isolated child process. All output paths are server assigned."""
    if tool not in TOOLS or not isinstance(data, dict):
        raise ValueError("未知研究工具或输入格式错误")
    if tool in {"single", "backtest", "race", "replay", "explore"}:
        with TemporaryDirectory() as temp:
            scratch = Path(temp)
            if tool in {"single", "backtest"}:
                return _single(tool, data, output, scratch, settings["cache"])
            path = scratch / "input.json"
            if tool == "explore":
                from .strategy_exploration import main

                assumptions = scratch / "assumptions.json"
                # Keep the original numeric representation in hash-verified documents.
                for target, name in ((assumptions, "assumptions"), (path, "decisions")):
                    if name + "_text" in data:
                        target.write_text(data[name + "_text"], encoding="utf-8")
                    else:
                        write_json(target, data[name])
                args = [
                    f"--decision-file={path}",
                    f"--assumptions={assumptions}",
                    f"--output-dir={output}",
                ]
                if data.get("cutoff"):
                    args.append(f"--cutoff={data['cutoff']}")
                return _cli(main, args, output / "exploration.json")
            write_json(path, data)
            if tool == "race":
                from .race_planner import main

                return _cli(
                    main,
                    [f"--scenario={path}", f"--output-dir={output}"],
                    output / "race-plan.json",
                )
            from .replay import main

            return _cli(main, [f"--input={path}", f"--output-dir={output}"], output / "replay.json")
    if tool == "evidence":
        evidence = SAMPLES.with_name("model-evidence.json.gz")
        with gzip.open(evidence, "rt", encoding="utf-8") as stream:
            return json.load(stream)[data["model"]]
    if tool == "audit":
        from .development_audit import audit_development

        return audit_development(output)
    if tool in {"pace", "event"}:
        return _backtest_archive(tool, data, output, settings)
    if tool == "driver":
        from .driver_analysis import AnalysisRequest, FastF1Provider, analyze_driver, save_analysis

        if data["source"] not in {"cache", "online"}:
            raise ValueError("请选择 FastF1 缓存或联网数据")
        request = AnalysisRequest(**{k: v for k, v in data.items() if k != "source"})
        provider = FastF1Provider(settings["cache"], data["source"] == "cache")
        from fastf1.exceptions import DataNotLoadedError

        try:
            report, laps = analyze_driver(request, provider)
        except DataNotLoadedError as exc:
            raise ValueError("FastF1 未能载入完整赛事数据，请检查缓存或数据源访问状态") from exc
        save_analysis(report, laps, output)
        return report
    if tool in {"capture", "log"}:
        return _raw(tool, data, output)
    if tool == "action":
        from .action_model import fit_pit_prior, predict

        return predict(
            settings["frozen"],
            settings["context"],
            data["candidate"],
            data.get("prior") or fit_pit_prior([], []),
        )
    if tool == "observation":
        from .observation_import import inspect_import, select_horizon

        report = inspect_import(data["envelope"], data["cutoff"], **data.get("options", {}))
        if data.get("horizon"):
            report["horizon"] = select_horizon(report, **data["horizon"])
        return report
    from .workbench_replay import replay_record

    return replay_record(json.loads(data["record_text"]) if "record_text" in data else data)


def tool_worker(connection, tool, data, output, settings):
    try:
        report = run_tool(tool, data, output, settings)
        output.mkdir(exist_ok=True)
        write_json(output / "result.json", report)
        connection.send({"status": "succeeded"})
    except Exception as exc:
        connection.send({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
    finally:
        connection.close()
