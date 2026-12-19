# The other seven markets

`mkt.caiso` and `mkt.ercot` are written by hand. MISO, PJM, ISO-NE, NYISO,
SPP, IESO and AESO go through [gridstatus][gs], normalized onto the same
`PriceSeries`.

[gs]: https://github.com/gridstatus/gridstatus

```bash
pip install 'mkt[grid]'
```

## Why two tiers

The two hand-rolled loaders exist because they encode findings that a generic
adapter would lose: the CAISO ancillary regions that answer with structural
zeros, the GMT columns that are the only unambiguous ones in an OASIS
response, the month-ish span beyond which OASIS stops answering. Those cost real
time to find and they are worth owning.

There is no comparable finding to protect for the other seven. What there is
instead is nine ISOs quietly changing endpoint shapes, and a maintained
library that tracks them is worth more than seven adapters this suite would
have to chase. So the wrapper's whole job is the boundary: take whatever
gridstatus returns and produce the one shape everything downstream sees.

That makes it an extra, not a dependency. `mkt` itself is numpy-only and
fetches with `urllib`; gridstatus brings pandas and a good deal besides, and
a library that wants a year of CAISO should not install pandas to get it.

## Coverage

| ISO | DAM | RTM (5-min) | RTH (hourly) |
|---|---|---|---|
| PJM | ✓ | ✓ | ✓ |
| ISONE | ✓ | ✓ | ✓ |
| NYISO | ✓ | ✓ | ✓ |
| MISO | ✓ | ✓ | — |
| SPP | ✓ | ✓ | — |
| IESO | ✓ | ✓ | — |
| CAISO | ✓ | ✓ | — |

`available(iso)` returns the row. Two absences are real rather than gaps in
the table:

**No hourly real-time for MISO, SPP, IESO or CAISO.** They publish five-minute
real-time and nothing between that and day-ahead. `RTH` is genuinely absent
and `to_hourly()` is how you get there — which averages, so the number means
what an hourly settlement would have meant.

**ERCOT is not routed here at all.** It has no per-dataset LMP methods in
gridstatus, and `mkt.ercot` is better anyway. Asking for it raises and says so.

**AESO has no LMP at any market.** Alberta runs a single-price energy pool, so
there is one province-wide price per interval and no node to ask about.
`load_lmp("AESO", ...)` raises `NoLocationalPrices`; `load_pool_price()` is
the call that makes sense. This is the one refusal that is a category error
rather than a missing dataset, which is why it has its own exception type.

## Three things the normalization absorbs

**Timestamps arrive in the market's own zone.** `Interval Start` comes back
tz-aware in `US/Eastern` for NYISO, `US/Central` for MISO. Because they are
aware, the conversion to UTC is exact rather than an interpretation — the
one respect in which this path is easier than ERCOT's local-time-plus-flag
format, where 1 a.m. on the fall-back day appears twice. A naive series is
refused rather than assumed UTC: guessing wrong shifts an entire market by
hours and nothing downstream would notice.

**Per-dataset methods, not `get_lmp(market=...)`.** The uniform spelling still
works and emits a `DeprecationWarning` on every call. gridstatus is moving to
one method per dataset, and a wrapper whose justification is absorbing
upstream churn should not be the thing that propagates it. A test asserts
every dispatch entry names a `get_lmp_*` method, so the table cannot drift
back.

**SPP's five-minute feed has two granularities.** It splits by settlement
location and by bus, which are different things rather than two names for one.
By-location is the one whose keys match its day-ahead feed, so that is the one
dispatched — otherwise a day-ahead/real-time spread at "the same node" would
be comparing two different nodes.

## What is checked offline

Everything this package owns: the dispatch table (every supported ISO
publishes DAM; every entry names a real market code and a per-dataset method),
the UTC conversion including the fall-back hour, the gap grid at both hourly
and five-minute resolution, and all four refusals. The refusal tests run
without gridstatus installed, which is deliberate — each is decidable from the
dispatch table alone, and an `ImportError` in place of "SPP does not publish
RTH" sends the reader to install a package that would not have fixed the call.

The live tests cover the fetch, which is the part that breaks when an upstream
moves. NYISO is keyless, so `-m live` against it is the cheapest real check of
the whole path, and one of those tests rebuilds the total from its components
to confirm `LMP = energy + congestion + loss` survives the normalization.

Versions matter here in a way they do not elsewhere in the suite: the dispatch
table is verified against **gridstatus 0.37.0**. When it moves, the live tests
are what tell you.
