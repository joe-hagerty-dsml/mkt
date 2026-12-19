# CAISO

OASIS is open, keyless and slow. It answers with a zip containing one CSV,
caps a request at roughly a month, and rate limits aggressively enough that a
year has to be pulled in pieces with a pause between them. All three are
handled in the loader, so a study asks for a year and gets one.

```python
from datetime import UTC, datetime
from mkt import caiso

px = caiso.load_lmp(
    "TH_NP15_GEN-APND",
    datetime(2025, 1, 1, tzinfo=UTC),
    datetime(2026, 1, 1, tzinfo=UTC),
    market="DAM",          # or "RTM" for five-minute
)
```

## What is loadable

| function | returns |
|---|---|
| `load_lmp(node, start, end, market=)` | Energy price. `DAM` hourly, `RTM` five-minute |
| `load_lmp_components(node, start, end, market=)` | A dict of `lmp`, `energy`, `congestion`, `loss` — OASIS's `LMP`, `MCE`, `MCC`, `MCL` |
| `load_ancillary(start, end, region=, market=)` | Reg up/down, spin, non-spin clearing |
| `load_renewables(start, end, market=)` | Output by fuel and trading hub. `ACTUAL` or a forecast |

`DAM` and `RTM` are different OASIS queries — `PRC_LMP` at version 12 and
`PRC_INTVL_LMP` at version 3 — not a parameter on one. The loader picks.

## Three things that cost real time

### The operating hour is Pacific prevailing time

Every row carries GMT interval start and end *and* an operating hour numbered
1 to 24 in local time. Only the GMT columns are read. The local hour is
ambiguous on a fall-back day and a loader keyed on it loses an hour a year
without raising. See [architecture](architecture.md#1-time-is-utc-and-interval-beginning).

### The LMP decomposes, and the parts are published

`LMP = MCE + MCC + MCL`. Most code discards the components and reconstructs
basis as a residual between a node and its hub, which conflates congestion with
losses and with whatever the reconstruction got wrong.

Keeping them makes nodal basis a *measured* quantity and makes the arithmetic
checkable — the decomposition either closes or the loader is wrong, and
`load_lmp_components` is what lets a consumer assert that.

### Three of the four ancillary regions are structural zeros

OASIS accepts `AS_CAISO`, `AS_SP26`, `AS_NP26` and `AS_CAISO_EXP`, and answers
all four without complaint. The first three are **reporting aggregates rather
than procurement regions** and come back as `0.00` for every product and every
hour.

A revenue stack built on one of them prices reserve at exactly nothing and
reads as a market with no ancillary value in it — which is a conclusion
somebody could publish.

Checked against 9 July 2025, a summer peak:

| region | reg-down | reg-up |
|---|---|---|
| `AS_CAISO` | 0.00 | 0.00 |
| `AS_SP26` | 0.00 | 0.00 |
| `AS_NP26` | 0.00 | 0.00 |
| **`AS_CAISO_EXP`** | **4.44** | **2.68** |

`AS_CAISO_EXP` is therefore the default, and the reason sits in the source
rather than in a changelog.

## Nodes worth knowing

| node | what it is |
|---|---|
| `TH_NP15_GEN-APND` | Northern hub. Liquid; the usual reference for a capture rate |
| `TH_SP15_GEN-APND` | Southern hub, where the solar is. Deeper duck curve, many more negative hours |
| `SLAP_PGEB-APND` | A PG&E Bay sub-LAP. Carries congestion the hubs do not |

A settled 2025 at all three, for scale — 8,760 hours each, no gaps:

| node | mean | p99 | max | hours below zero |
|---|---|---|---|---|
| NP15 | $38.2 | $72.1 | $106.4 | 288 |
| SP15 | $32.2 | $70.5 | $112.6 | 976 |
| PG&E Bay | $41.7 | $75.2 | $112.0 | 204 |

The cheapest node is the most volatile one, which is why it is also the most
valuable to a battery.
