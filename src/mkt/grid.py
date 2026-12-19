r"""The other seven markets, via ``gridstatus``.

``mkt.caiso`` and ``mkt.ercot`` are hand-rolled because they encode findings
those loaders earned: the CAISO ancillary regions that answer with structural
zeros, the GMT columns that are the only unambiguous ones, the month-ish span
beyond which OASIS stops answering. There is no comparable finding to protect for the
other seven markets, and a maintained library that tracks nine ISOs' endpoints
is worth more than nine adapters this suite would have to chase. So these wrap
`gridstatus <https://github.com/gridstatus/gridstatus>`_ and normalize its
output onto :class:`mkt.PriceSeries`, which is the only shape anything
downstream sees.

An extra, not a dependency. ``mkt`` itself is numpy-only and fetches with
``urllib``; ``gridstatus`` brings pandas and a good deal besides. A library
that wants a year of CAISO should not install pandas to get it::

    pip install 'mkt[grid]'

Three things about ``gridstatus`` that the normalization exists to absorb
------------------------------------------------------------------------
**Its timestamps are ISO-local, not UTC.** ``get_lmp`` returns ``Interval
Start`` as a tz-aware series in the market's own zone - ``US/Eastern`` for
NYISO, ``US/Central`` for MISO. They are interval-beginning, which matches
this package, and they are tz-aware, which makes the conversion exact rather
than a guess: unlike ERCOT's local-time-plus-a-flag, there is no ambiguous
hour to resolve. Every loader here converts to UTC at the boundary, because
the whole point of :class:`PriceSeries` is that a model downstream cannot tell
one ISO from another.

**``get_lmp`` is on its way out.** The uniform ``get_lmp(market=...)`` call
still works and emits a ``DeprecationWarning`` on every invocation; gridstatus
is moving to one method per dataset, and SPP and IESO never had the uniform
spelling at all. :data:`DISPATCH` names a per-dataset method for every market,
so this wrapper absorbs that migration instead of propagating it - which is
the entire reason to have a wrapper rather than calling gridstatus directly
from four libraries.

**AESO has no locational prices at all, and never will.** Alberta runs a
single-price energy pool: there is one province-wide price per interval, so
there is no node to ask about and no congestion component to decompose. Asking
for an LMP there is a category error rather than a missing feature, and it
raises saying so. :func:`load_pool_price` is the right call, and the node it
reports is ``"AESO"`` because that is genuinely the granularity.

What is deliberately not here
-----------------------------
No caching. ``gridstatus`` has its own fetch path and wrapping
:class:`mkt.Cache` around a pandas DataFrame means serializing it to JSON and
back, which costs more than the request on anything short. The place to cache a
multi-year pull is :mod:`quay.store`, which holds it as a table rather than as
a pile of request hashes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np

from mkt.series import PriceSeries

__all__ = [
    "load_lmp",
    "load_pool_price",
    "MARKETS",
    "DISPATCH",
    "SUPPORTED",
    "NoLocationalPrices",
    "UnsupportedMarket",
]

MARKETS = {
    "DAM": "DAY_AHEAD_HOURLY",
    "RTM": "REAL_TIME_5_MIN",
    "RTH": "REAL_TIME_HOURLY",
}
"""This package's market codes to ``gridstatus``'s.

``mkt`` says DAM and RTM because that is what a trading desk says; gridstatus
spells out the interval. The mapping is here so the vocabulary downstream does
not change when the dependency does.
"""

DISPATCH: dict[str, dict[str, str]] = {
    # iso -> market code -> method name on the gridstatus class.
    "MISO": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
    },
    "PJM": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
        "RTH": "get_lmp_real_time_hourly",
    },
    "ISONE": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
        "RTH": "get_lmp_real_time_hourly",
    },
    "NYISO": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
        "RTH": "get_lmp_real_time_hourly",
    },
    "SPP": {
        "DAM": "get_lmp_day_ahead_hourly",
        # SPP's five-minute feed splits by settlement location and by bus, and
        # they are different granularities rather than two names for one
        # thing. By-location is the one whose keys match its day-ahead feed.
        "RTM": "get_lmp_real_time_5_min_by_location",
    },
    "IESO": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
    },
    # Available here as a cross-check against the hand-rolled mkt.caiso, which
    # is the one to prefer: it carries the ancillary-region finding and the
    # OASIS windowing that this wrapper does not.
    "CAISO": {
        "DAM": "get_lmp_day_ahead_hourly",
        "RTM": "get_lmp_real_time_5_min",
    },
}
"""Which call each market answers to, verified against gridstatus 0.37.0.

Per-dataset methods throughout, not ``get_lmp(market=...)``. The uniform
spelling still works and emits a DeprecationWarning on every call - gridstatus
is moving to one method per dataset, and a wrapper whose whole justification
is absorbing upstream churn should not be the thing that propagates it.

Two absences are real rather than oversights. **ERCOT has neither spelling**,
which is moot because :mod:`mkt.ercot` is hand-rolled and better. **MISO, SPP,
IESO and CAISO have no hourly real-time feed** - they publish five-minute
real-time and nothing between that and day-ahead, so ``RTH`` is genuinely
absent and :meth:`PriceSeries.to_hourly` is how you get there.
"""

SUPPORTED = tuple(DISPATCH)

_CLASSES = {
    "MISO": "MISO",
    "PJM": "PJM",
    "ISONE": "ISONE",
    "NYISO": "NYISO",
    "SPP": "SPP",
    "IESO": "IESO",
    "CAISO": "CAISO",
    "AESO": "AESO",
}


class NoLocationalPrices(ValueError):
    """The market does not have locational prices, by design rather than gap."""


class UnsupportedMarket(ValueError):
    """This ISO does not publish the requested market through gridstatus."""


def _require_gridstatus():
    try:
        import gridstatus
    except ImportError as exc:  # pragma: no cover - exercised by the extras test
        raise ImportError(
            "the gridstatus-backed markets need: pip install 'mkt[grid]'. "
            "mkt.caiso and mkt.ercot are hand-rolled and work without it."
        ) from exc
    return gridstatus


def _code(iso: str) -> str:
    """Resolve and validate an ISO name without importing ``gridstatus``.

    Kept separate from the client construction so that every argument
    refusal - an unknown ISO, a pool market, a market an ISO does not
    publish - is reported the same way whether or not the extra is
    installed. An ImportError in place of "SPP does not publish RTH" sends
    the reader to install a package that would not have helped.
    """
    code = iso.upper()
    if code == "AESO":
        raise NoLocationalPrices(
            "AESO has no locational marginal prices: Alberta runs a single-price "
            "energy pool, so there is one province-wide price per interval and no "
            "node to ask about. Use mkt.grid.load_pool_price instead."
        )
    if code not in DISPATCH:
        hint = (
            " ERCOT is not routed through gridstatus - it has no per-dataset LMP "
            "methods there, and mkt.ercot is hand-rolled and better."
            if code == "ERCOT"
            else ""
        )
        raise UnsupportedMarket(
            f"unknown ISO {iso!r}; gridstatus-backed markets are {SUPPORTED}.{hint}"
        )
    return code


def _client(code: str):
    gridstatus = _require_gridstatus()
    return getattr(gridstatus, _CLASSES[code])()


def _to_utc_naive(series: Any) -> np.ndarray:
    """A tz-aware pandas series to UTC-naive ``datetime64[s]``.

    gridstatus hands back the market's own zone. The values are tz-aware, so
    this is an exact conversion rather than an interpretation - which is the
    one respect in which it is easier than ERCOT, whose local timestamps come
    with a separate daylight-saving flag and an hour that appears twice.
    """
    if series.dt.tz is None:
        # Not expected from gridstatus, but a naive series silently treated as
        # UTC would shift a whole market by hours, so it is refused instead.
        raise ValueError(
            "gridstatus returned naive timestamps; refusing to assume a zone, "
            "because guessing wrong shifts an entire market by hours"
        )
    return series.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[s]")


def load_lmp(
    iso: str,
    node: str,
    start: datetime,
    end: datetime,
    *,
    market: str = "DAM",
    component: str = "LMP",
) -> PriceSeries:
    """Locational marginal price for one node, as a :class:`PriceSeries`.

    Parameters
    ----------
    iso:
        One of :data:`SUPPORTED`. ``AESO`` raises - see
        :class:`NoLocationalPrices`.
    node:
        The node, hub or zone as the ISO names it. Passed through verbatim;
        every market spells its own hubs differently and normalizing them
        here would be inventing a vocabulary.
    market:
        ``DAM``, ``RTM`` or ``RTH``.
    component:
        ``LMP``, ``Energy``, ``Congestion`` or ``Loss``. The decomposition is
        published beside the total and keeping it is what makes nodal basis a
        measured quantity rather than a residual.

    Gaps stay gaps: intervals the ISO did not publish come back ``nan`` on a
    complete grid rather than being dropped, so
    :meth:`PriceSeries.coverage` can report them.
    """
    code = _code(iso)
    if market not in MARKETS:
        raise UnsupportedMarket(f"market must be one of {sorted(MARKETS)}, got {market!r}")
    if market not in DISPATCH[code]:
        raise UnsupportedMarket(
            f"{code} does not publish {market} through gridstatus; it has {sorted(DISPATCH[code])}"
        )

    method_name = DISPATCH[code][market]
    frame = getattr(_client(code), method_name)(date=start, end=end, verbose=False)

    if "Location" in frame.columns:
        frame = frame[frame["Location"].astype(str) == node]
    if frame.empty:
        raise ValueError(
            f"{code} returned no rows for {node!r} between {start:%Y-%m-%d} and "
            f"{end:%Y-%m-%d}. An empty response is a failed query rather than a "
            "quiet market - check the node spelling against the ISO's own list."
        )
    if component not in frame.columns:
        raise ValueError(
            f"{code} {market} does not carry a {component!r} column; it has "
            f"{[c for c in frame.columns if c in ('LMP', 'Energy', 'Congestion', 'Loss')]}"
        )

    frame = frame.sort_values("Interval Start").drop_duplicates("Interval Start")
    stamps = _to_utc_naive(frame["Interval Start"])
    values = frame[component].to_numpy(dtype=float)
    minutes = 5 if market == "RTM" else 60
    stamps, values = _on_a_complete_grid(stamps, values, minutes)

    return PriceSeries(
        timestamps=stamps,
        values=values,
        interval_minutes=minutes,
        iso=code,
        node=node,
        product="energy",
        market=market,
        units="USD/MWh",
        source=f"gridstatus {_CLASSES[code]}.{method_name}",
    )


def load_pool_price(start: datetime, end: datetime) -> PriceSeries:
    """Alberta's pool price - one province-wide price per hour.

    The AESO answer to :func:`load_lmp`. Reported with ``node="AESO"`` because
    that is the actual spatial granularity of the market, not a placeholder
    for a node nobody looked up.
    """
    gridstatus = _require_gridstatus()
    client = gridstatus.AESO()
    frame = client.get_pool_price(date=start, end=end, verbose=False)
    if frame.empty:
        raise ValueError(f"AESO returned no pool price between {start} and {end}")
    column = next(
        (c for c in ("Pool Price", "Price", "LMP") if c in frame.columns),
        None,
    )
    if column is None:
        raise ValueError(f"no price column in AESO response; got {list(frame.columns)}")
    frame = frame.sort_values("Interval Start").drop_duplicates("Interval Start")
    stamps, values = _on_a_complete_grid(
        _to_utc_naive(frame["Interval Start"]), frame[column].to_numpy(dtype=float), 60
    )
    return PriceSeries(
        timestamps=stamps,
        values=values,
        interval_minutes=60,
        iso="AESO",
        node="AESO",
        product="energy",
        market="POOL",
        units="CAD/MWh",
        source="gridstatus AESO.get_pool_price",
    )


def _on_a_complete_grid(
    stamps: np.ndarray, values: np.ndarray, minutes: int
) -> tuple[np.ndarray, np.ndarray]:
    """Reindex onto the regular grid the interval implies, filling gaps with nan.

    A missing interval is the thing this package refuses to hide. Returned as
    published, a gap is simply absent and every consumer counting intervals
    gets a different answer; on a complete grid it is ``nan``, and
    :meth:`PriceSeries.coverage` can say how many there are.
    """
    if stamps.size == 0:
        return stamps, values
    step = np.timedelta64(minutes, "m")
    grid = np.arange(stamps[0], stamps[-1] + step, step, dtype="datetime64[s]")
    out = np.full(grid.size, np.nan)
    # searchsorted rather than a dict: a year of five-minute intervals is
    # 105,000 points and the lookup is the only part of this that is hot.
    where = np.searchsorted(grid, stamps)
    valid = (where < grid.size) & (grid[np.clip(where, 0, grid.size - 1)] == stamps)
    out[where[valid]] = values[valid]
    return grid, out


def available(iso: str) -> list[str]:
    """Markets this ISO publishes through gridstatus.

    >>> available("SPP")
    ['DAM', 'RTM']
    >>> available("AESO")
    []
    """
    return sorted(DISPATCH.get(iso.upper(), {}))


def _utc(value: datetime) -> datetime:  # pragma: no cover - trivial
    return value if value.tzinfo else value.replace(tzinfo=UTC)
