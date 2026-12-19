"""Power market data, fetched once and normalized at the edge.

Four libraries in this suite want the same prices. ``arb`` scores a
dispatch against them, ``nodal`` forecasts them, ``firm`` needs the
generation published beside them, and ``filt`` wants their tails. The
loaders used to live inside ``arb``, which made the one library that
consumes prices also the library that owns them - so anything else
wanting a year of CAISO had the choice of depending on a dispatch
optimizer or writing the fetch again.

What is here is only the fetch, the cache and the normalization. There
is no modelling, deliberately: a package that both retrieves data and
has opinions about it is one that cannot be audited by looking at the
data.

Two conventions are load-bearing and belong at this edge rather than in
any consumer.

**Timestamps are UTC and interval-beginning.** ISOs disagree about both.
CAISO publishes GMT interval bounds alongside an operating hour in
Pacific prevailing time; ERCOT publishes local time with a separate
daylight-saving flag. Normalizing here is the only place it happens once.

**A gap is a gap.** Missing intervals are ``nan``, never forward-filled
and never dropped, and :meth:`PriceSeries.coverage` says how many there
are - because a backtest run over a series with a silent hole reports a
number no asset could have achieved.
"""

from __future__ import annotations

from mkt.series import Cache, PriceSeries

__version__ = "0.2.0"

__all__ = ["Cache", "PriceSeries"]

# mkt.grid is deliberately not imported here. It needs gridstatus, which
# brings pandas, and importing mkt should not cost that for the two loaders
# that do not use it: `from mkt import grid` when you want the other markets.
