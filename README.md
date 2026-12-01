# F1 Strategy Optimizer

[简体中文](README.zh-CN.md) · [Workbench guide](docs/workbench.md) · [CLI and Python API](docs/cli-guide.md)

A local Python workbench for exploring Formula 1 pit strategy. Rewind a race to a specific lap, inspect the lap times, tyre ages and gaps available at that point, then compare staying out with stopping now or later. Each run records the observed data, your assumptions and the simulated finishing order.

![The workbench home screen with entries for historical data, strategy research and research tools](docs/assets/workbench-overview.png)

## Run the workbench

Use Python 3.10–3.13. In a virtual environment, run:

```sh
git clone https://github.com/M10-Z/f1-strategy-optimizer.git
cd f1-strategy-optimizer
python -m pip install .
f1-workbench
```

Open [the local workbench](http://127.0.0.1:8765). For a first run, choose **策略研究** (strategy research), select **Bahrain 2023 · 15:18 UTC · Leclerc**, review the assumed pit loss and compare the plans. The bundled example runs offline after installation. Its default horizon covers five cars over six laps.

## Choose a workflow

| Goal | Where to start | What you get |
|---|---|---|
| Replay a race decision | **策略研究** · bundled Bahrain snapshots | Compare the top three plans with staying out, reveal the observed next lap and export a replayable JSON record. [Walkthrough](docs/workbench.md) |
| Plan stops and tyre stints | **研究工具** · single-car or multi-car planning | Optimise modelled race time, compare opponent responses, plan two teammates together or replan as the race unfolds. [Planning examples](docs/cli-guide.md) |
| Evaluate lap-time forecasts | **研究工具** · forecast, backtest and audit | Compare forecasts on matching targets and inspect error, coverage and abstentions. [Forecast evaluation](docs/field-pace-v3.zh-CN.md) |
| Explore historical data | **历史数据** · OpenF1 race browser | Browse finished races by year and driver, inspect laps and tyre stints, and export observations. [Data sources](docs/data-and-rules.md) |

The **研究工具** page brings together 15 tools, including driver analysis, CSV import, archive evaluation and receipt-log verification. It saves completed runs and their JSON, CSV and plot files. FastF1 workflows require `python -m pip install ".[data]"` and a usable cache or upstream data connection.

## What the validation shows

The default lap-time model is **v1**. On 520 jointly scored targets from three held-out 2023 races, the optional **v3** model reduced mean absolute error from **1.7689 s to 1.7579 s**. Both models covered **45.61%** of applicable driver snapshots. Error fell in Saudi Arabia and rose in Australia and Japan. Simulated positions depend on the selected field, horizon and scenario assumptions. [Per-race results](docs/field-pace-v3.zh-CN.md) · [Methodology](docs/methodology.md)

[Documentation index](docs/README.md) · [Contributing and tests](CONTRIBUTING.md) · [MIT license](LICENSE)

An independent research project. Third-party race data and trademarks retain their respective terms.
