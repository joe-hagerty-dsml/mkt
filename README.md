# mkt

**Power market data: fetch, cache, normalize. No modelling.**

[![ci](https://github.com/joe-hagerty-dsml/mkt/actions/workflows/ci.yml/badge.svg)](https://github.com/joe-hagerty-dsml/mkt/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](https://www.python.org/downloads/)
[![license](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![code style](https://img.shields.io/badge/style-ruff-261230.svg)](https://github.com/astral-sh/ruff)

Four libraries in this suite want the same prices. [`arb`](https://github.com/joe-hagerty-dsml/arb)
scores a dispatch against them, [`nodal`](https://github.com/joe-hagerty-dsml/nodal)
forecasts them, [`firm`](https://github.com/joe-hagerty-dsml/firm) needs the
generation published beside them, and [`filt`](https://github.com/joe-hagerty-dsml/filt)
wants their tails.

The loaders used to live inside `arb`, which made the one library that
*consumes* prices also the library that *owns* them — so anything else wanting
a year of CAISO had the choice of depending on a dispatch optimizer or writing
the fetch a second time.

There is no modelling here, deliberately. A package that both retrieves data
and has opinions about it is one you cannot audit by looking at the data.

## Install

```bash
pip install git+https://github.com/joe-hagerty-dsml/mkt.git
```

## Quickstart

```python
from datetime import UTC, datetime
from mkt import caiso

prices = caiso.load_lmp(
    "TH_NP15_GEN-APND",
    datetime(2024, 1, 1, tzinfo=UTC),
    datetime(2025, 1, 1, tzinfo=UTC),
    market="DAM",
)
print(len(prices.values), prices.coverage())
```

CAISO OASIS is open and keyless. A year arrives in pieces because OASIS caps a
request at roughly a month and rate limits on top of that; the loader handles
the splitting and the pauses, and the on-disk cache means the second call to
the same window does not go out at all.

## The two conventions that are load-bearing

**Timestamps are UTC and interval-beginning.** ISOs disagree about both. CAISO
publishes GMT interval bounds alongside an operating hour in Pacific prevailing
time; ERCOT publishes local time with a separate daylight-saving flag. Only the
GMT columns are read, because the local hour is ambiguous twice a year and a
battery that charges in the repeated hour of a fall-back day is not a bug worth
reproducing.

**A gap is a gap.** Missing intervals are `nan` — never forward-filled, never
dropped — and `PriceSeries.coverage()` says how many there are. A backtest run
over a series with a silent hole in it reports a capture rate no asset could
have achieved.

## What is here

| | |
|---|---|
| `mkt.PriceSeries` | A timestamp grid, a value per interval, and enough provenance to say where it came from |
| `mkt.Cache` | On-disk, keyed by the query. OASIS is slow; a study should pay for it once |
| `mkt.caiso` | LMP (day-ahead hourly, real-time five-minute), its energy/congestion/loss components, ancillary clearing, renewable output |
| `mkt.ercot` | The same shapes, behind an API key the public endpoint now requires |

### Two traps that cost real time

**The LMP decomposes and the parts are published.** Every interval carries
`LMP` beside `MCE` (energy), `MCC` (congestion) and `MCL` (losses).
`load_lmp_components` keeps them, which is what makes nodal basis a measured
quantity rather than a residual.

**Three of the four ancillary regions answer with structural zeros.**
`AS_CAISO`, `AS_SP26` and `AS_NP26` are reporting aggregates rather than
procurement regions, so a stack built on them prices ancillary at exactly
nothing and looks like a market with no reserve value in it. The default is
`AS_CAISO_EXP`, checked against 9 July 2025: it cleared reg-down at 4.44 and
reg-up at 2.68 USD/MW-h while all three of the others sat at 0.00 for every
product and every hour.

## Tests

```bash
pytest                 # offline: parsing, windowing, cache, gap handling
pytest -m live         # also hits OASIS for one real day
pytest -m "not live"   # offline only, for CI without network
```

The live test is there on purpose. A data package whose fetch is never
exercised is tested everywhere except where it breaks.

## Documentation

| | |
|---|---|
| [Data architecture](docs/architecture.md) | The three layers, the `PriceSeries` contract, the four decisions, and how to add an ISO |
| [CAISO](docs/caiso.md) | Endpoints, the LMP decomposition, the ancillary-region trap, nodes worth knowing |
| [ERCOT](docs/ercot.md) | Credentials, hour-ending, the fall-back hour, and what is untested |
| [The other seven markets](docs/grid.md) | Why two tiers, per-ISO market coverage, and what the gridstatus wrapper absorbs |
