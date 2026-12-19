# Data architecture

## The shape of the problem

An ISO publishes prices. Four libraries want them. Between those two facts sit
a surprising number of decisions that are easy to make badly and hard to notice
having made badly, because a wrong answer here looks exactly like a right one —
it is a float in the correct units on a plausible timestamp.

This document is what those decisions are and why each went the way it did.

## Three layers, and a hard boundary

```
   ISO endpoint
        │
        ▼
   ┌──────────┐   request shaping: window splitting, retries, rate limiting,
   │  fetch   │   zip/CSV unpacking. Knows one ISO's quirks and nothing else.
   └────┬─────┘
        │   raw rows (list[dict], exactly as published)
        ▼
   ┌──────────┐   keyed by the request, not the response. Survives a partial
   │  cache   │   year. A truncated write is a miss, never a hit.
   └────┬─────┘
        │
        ▼
   ┌──────────┐   UTC, interval-beginning, gaps as nan, provenance attached.
   │normalize │   Where every ISO stops being different.
   └────┬─────┘
        │   PriceSeries
        ▼
   arb · nodal · firm · filt
```

Two tiers feed the fetch layer. CAISO and ERCOT are hand-rolled, because each
encodes findings a generic adapter would lose. The other seven markets wrap
[gridstatus](grid.md) and join at the normalize step — same contract, same
tests on the output, one dependency instead of seven adapters to maintain.
The tier a series came from is not visible below the boundary, which is the
whole point of having one.

**The boundary is the point.** Above it, code may know that CAISO answers with
a zip and ERCOT wants a bearer token. Below it, nothing may. A consumer that
can tell which ISO filled an array is a consumer whose results depend on the
ISO's publishing conventions, and a backtest that behaves differently depending
on who published the prices is not measuring the strategy.

**No modeling crosses the boundary either.** This package does not interpolate,
does not de-spike, does not seasonally adjust and does not fill. Every one of
those is a modeling choice with a defensible case, and every one of them is
somebody else's to make and to justify — if they live here, a disagreement
between two studies becomes an argument about which layer introduced it.

## `PriceSeries`: the contract

```python
PriceSeries(
    timestamps,          # np.datetime64[s], UTC, interval-beginning, increasing
    values,              # float, nan where absent
    interval_minutes,    # 5 for real-time, 60 for day-ahead
    iso, node,           # provenance, carried so a figure can name its source
    product="energy",    # energy | reg_up | reg_down | spin | non_spin | ...
    market="DAM",        # DAM | RTM
    units="USD/MWh",     # USD/MW-h for capacity products
    source="",
)
```

Deliberately narrow. Everything a consumer needs to compute with, and enough
provenance that a results table can name its own source without the caller
tracking it in parallel — which is the usual way a chart ends up labelled with
the wrong node.

Methods that matter:

| | |
|---|---|
| `coverage()` | `intervals`, `expected`, `finite`, `missing`, `coverage`. Not a single number, because "8,000 of 8,760" and "8,000 of 8,000" are different situations |
| `gaps()` | Missing runs as timestamp pairs. One four-hour outage and four scattered hours are different problems and a count cannot distinguish them |
| `to_hourly()` | Averages sub-hourly up. Never samples — see below |
| `describe()` | One paragraph a human can read in a log |

## The four decisions

### 1. Time is UTC and interval-beginning

ISOs disagree about both, and both disagreements are load-bearing.

CAISO publishes GMT interval bounds *and* an operating hour numbered 1–24 in
Pacific prevailing time. Only the GMT columns are read. ERCOT publishes local
time with a separate daylight-saving flag, and the flag is the only thing
distinguishing the two 1 a.m. hours of a fall-back day.

A loader that keys on the local label silently overwrites one of those hours
with the other. What comes out the far end is a schedule that charges in an
hour which happened twice, settled against a price from the hour it did not run
in. It does not raise. The revenue is simply wrong by a plausible amount, once
a year, in a direction nobody can predict.

Interval-*beginning* rather than ending for the same reason in miniature: it is
a convention, it has to be one or the other, and the failure from mixing them is
a one-interval shift that looks like a slightly worse forecast rather than like
a bug.

### 2. A gap is a gap

Missing intervals are `nan`. Not forward-filled, not dropped, not zero.

- **Forward-filling** hands the optimizer a flat price it declines to trade.
  That looks like prudence.
- **Dropping** shortens the series and shifts every later hour by one. That
  looks like nothing at all.
- **Zero** is worse than both, because zero is a real clearing price — CAISO
  prints it, and negative prices too. An absent price treated as zero puts free
  energy into a backtest.

All three report a capture rate no asset could have achieved, and none of them
announces itself. So the hole is kept, and `coverage()` is how a study says out
loud that it looked.

### 3. Sub-hourly averages up, never samples

Five-minute real-time and hourly day-ahead are different products. Comparing a
five-minute price to a day-ahead schedule by taking the first interval of each
hour is a sampling error that correlates with volatility: it is worst exactly
when the hour is interesting.

`to_hourly()` takes the mean over the interval and propagates `nan` — an hour
that is entirely missing stays missing through aggregation rather than becoming
the average of nothing.

### 4. The cache is keyed by the request

```
~/.cache/mkt/<iso>/<sha256 of the query dict>.json
```

Keyed by what was asked, not by what came back. Three consequences, all wanted:

- A rerun of a year-long study is free and reproducible.
- A transient failure halfway through a year does not cost the part that
  already succeeded — the windows that landed are still on disk.
- A truncated write is a cache *miss*, not a corrupt hit. The file is parsed on
  read and deleted if it does not parse.

`MKT_CACHE` overrides the root. Nothing expires: ISO settlement data is revised
on a published schedule rather than continuously, so a stale cache is a
reproducibility feature and a conscious refetch is the way to move off it.

## Adding an ISO

First decide the tier. If gridstatus covers it, add a `DISPATCH` row naming
the per-dataset method for each market it publishes, and the work is done —
the normalization and its tests are already there. Hand-roll it only when
there is something to protect that a generic adapter would drop: an
undocumented cap, a column that is the only unambiguous one, a product that
answers with structural zeros.

A hand-rolled loader owes four things, and the contract is the whole interface:

1. **Request shaping** — window splitting under whatever cap the endpoint has,
   retries with a pause that respects its rate limit, and whatever unwrapping
   its transport requires.
2. **Timestamps in UTC**, resolved from the publisher's own unambiguous field
   rather than from a local label.
3. **A full grid** — one row per interval over the requested span, `nan` where
   the publisher returned nothing.
4. **Provenance** — `iso`, `node`, `product`, `market`, `units` filled in.

What it must *not* do is interpret. If the ISO publishes something strange, the
strangeness belongs in the module's docstring and in a test, not smoothed away
before a consumer can see it.

## Testing position

Forty-six tests run offline against recorded shapes, because a suite that
needs a working internet connection fails for reasons unrelated to the code.
They cover the parsing traps: blank is `nan` and not zero, hour-ending 24 is the
last hour of its day, the repeated fall-back hour is separated by its flag,
sub-hourly averages rather than samples, a truncated cache file is a miss.
Three of them skip without pandas, which only the gridstatus tier needs.

Five tests hit live endpoints and are marked rather than removed. They pass
against real CAISO, NYISO and SPP, which is the only check the dispatch table
has had against gridstatus 0.37.0 that was not a reading of its source. A data
package whose fetch is never exercised is tested everywhere except where it
breaks. CI deselects them with `-m "not live"` — a red build caused by an ISO
having a bad morning teaches the team to ignore red builds, which costs more
than the coverage is worth. A person running the suite before a release
should not deselect them.

ERCOT's parsers are tested. Its request path is tested nowhere, because the
account that would exercise it has no key. That is written down rather than
left to be discovered.
