# RaptorDCA Pro

RaptorDCA Pro is a local web application for backtesting Dollar Cost Averaging (DCA) and grid strategies. DCA means buying in small steps over time instead of all at once. You set the buying and selling rules, run them against five years of daily prices, and read the result as charts and metrics. A strategy can then be followed on current prices in the Lockdown dashboard. Its trades are simulated; no orders are sent to an exchange.

## Contents

- [Features](#features)
- [Installation](#installation)
- [Usage](#usage)
- [Strategy modules](#strategy-modules)
- [Data and configuration](#data-and-configuration)
- [Project structure](#project-structure)
- [Technology](#technology)
- [Disclaimer](#disclaimer)

## Features

| Area | What it does |
| --- | --- |
| Strategy builder | Turns each strategy module on or off, sets its values and saves the setup as a JSON file. |
| Backtest report | Shows final value, money put in, net profit and maximum drawdown, with charts for portfolio value, drawdown and monthly returns. |
| Performance metrics | Compares CAGR, volatility, Sharpe, Sortino and Calmar ratios, win rate and more across several time windows. |
| Monte Carlo analysis | Reshuffles the strategy's daily returns up to 1,000 times to show the range of possible outcomes. |
| Leaderboard and history | Lists past runs so they can be compared, searched and run again. |
| Lockdown dashboard | Follows simulated sessions on current prices, with trades, deposits, withdrawals and system logs. |

## Installation

Python 3 is required.

```bash
git clone https://github.com/darciarch/Raptor-DCA-Engine
cd Raptor-DCA-Engine
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install flask pandas numpy yfinance plotly apscheduler
```

## Usage

```bash
python run.py
```

The browser opens the report at `http://127.0.0.1:5000/report`, which is the home page. It shows the last strategy you ran. On first start it runs `example`, a sample strategy included in `configs/`.

> **Note:** If port 5000 is already in use, `run.py` force-stops the process that is using it. Close anything important on that port first.

1. In the report, choose the strategy name in the top bar, then **Start page**. To change the strategy you are looking at, choose **Edit config** instead and continue with step 3.
2. Choose **Create new strategy**, or load a saved one.
3. Enter a Yahoo Finance ticker such as `BTC-USD` or `SPY`, and set the modules.
4. Name the strategy and choose **Save and continue**.
5. Set the number of Monte Carlo runs (0 skips the step) and choose **Start backtest**.
6. Read the report. Click a chart to zoom with the scroll wheel, or open it in fullscreen.

To follow the strategy on current prices, choose the lock icon in the report and enter a starting capital.

## Strategy modules

All modules run inside one engine, `UniversalStrategy`, and can be combined.

| Module | Behaviour |
| --- | --- |
| Core settings | Ticker, take profit, stop loss, trailing stop and DCA multiplier. |
| Initial Investment | Splits a lump sum into parts and invests them on a monthly schedule. |
| Drawdown Buys | Buys more when the price falls past set thresholds. |
| Adaptive Grid | Keeps buying in steps as the price drops. |
| Harvesting | Sells a share of the position as the price rises. |

To add a module, write its class in `strategies/components.py` and connect it in `strategies/universal.py`. The parameters it returns from `get_parameters()` appear in the strategy builder automatically.

## Data and configuration

| Path | Content |
| --- | --- |
| `configs/` | Saved strategies, one JSON file each. |
| `db_data/lockdown.db` | SQLite database with sessions, trades, logs and backtest history. Created on first start. |
| `results/history.json` | Copy of the backtest history in JSON. |

Prices are downloaded from Yahoo Finance on every run, so an internet connection is required. The charts and fonts are also loaded from the internet.

## Project structure

```text
run.py                    Entry point
app/
  web.py                  Pages, configuration and history routes
  core.py                 Backtest engine and strategy base class
  metrics.py              Performance metrics
  monte_carlo.py          Monte Carlo simulation
  visualizer.py           Charts and report tables
  lockdown.py             Live session engine
  lockdown_routes.py      Lockdown routes
  market_data.py          Price data preparation
  database.py             Database connection and tables
  repository.py           Database queries
  services/               Backtest workflow
strategies/
  universal.py            Main strategy
  components.py           Strategy modules
templates/                HTML pages and shared macros
static/
  theme.css               Shared colours and components
  home.css                Start page and strategy builder
  report.css              Report and fullscreen charts
  lockdown.css            Lockdown dashboard
  icons.svg               Icon set
  *.js                    Browser code
configs/                  Saved strategies
db_data/                  Database folder
```

To change the look of every page at once, edit the variables at the top of `static/theme.css`. The chart colours used by the report are defined at the top of `app/visualizer.py`.

## Technology

Python, Flask, pandas, NumPy, Plotly, yfinance, APScheduler and SQLite. The interface is plain HTML, CSS and JavaScript, with no build step.

## Disclaimer

This software is for educational and research purposes only and is not financial advice. Trading cryptocurrencies involves significant risk.
