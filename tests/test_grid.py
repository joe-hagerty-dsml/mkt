"""Tests for the gridstatus-backed markets.

The offline tests cover the normalization, which is the part this package
owns: the dispatch table, the UTC conversion, the gap grid, and the two
refusals. The live tests cover the fetch, which is the part that breaks when
an upstream moves.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from mkt import PriceSeries
from mkt.grid import (
    DISPATCH,
    MARKETS,
    SUPPORTED,
    NoLocationalPrices,
    UnsupportedMarket,
    _on_a_complete_grid,
    _to_utc_naive,
    available,
    load_lmp,
)


# ======================================================================
# the dispatch table
# ======================================================================
def test_every_supported_iso_publishes_a_day_ahead_market():
    """DAM is the one every organized market has, and the one arb needs."""
    for iso in SUPPORTED:
        assert "DAM" in DISPATCH[iso], iso


def test_every_dispatch_market_is_a_known_market_code():
    for iso, markets in DISPATCH.items():
        for code in markets:
            assert code in MARKETS, f"{iso} claims an unknown market {code!r}"


def test_no_market_routes_through_the_deprecated_uniform_call():
    """get_lmp(market=...) still works and warns on every call.

    A wrapper whose justification is absorbing upstream churn should not be
    the thing that propagates it, so every entry names a per-dataset method.
    """
    for iso, markets in DISPATCH.items():
        for code, method in markets.items():
            assert method.startswith("get_lmp_"), f"{iso} {code} -> {method!r}"


def test_ercot_is_not_routed_through_gridstatus():
    """It has no per-dataset LMP methods there, and mkt.ercot is better."""
    assert "ERCOT" not in DISPATCH
    with pytest.raises(UnsupportedMarket, match="mkt.ercot is hand-rolled"):
        load_lmp("ERCOT", "HB_WEST", datetime(2026, 1, 1), datetime(2026, 1, 2))


def test_the_isos_without_an_hourly_real_time_feed_say_so():
    """MISO, SPP, IESO and CAISO publish 5-minute RT and nothing between."""
    for iso in ("MISO", "SPP", "IESO", "CAISO"):
        assert "RTH" not in DISPATCH[iso], iso
    assert "RTH" in DISPATCH["PJM"]


def test_available_reports_nothing_for_a_pool_market():
    assert available("AESO") == []
    assert available("SPP") == ["DAM", "RTM"]


# ======================================================================
# the two refusals
# ======================================================================
def test_asking_aeso_for_an_lmp_is_refused_as_a_category_error():
    """Alberta is a single-price pool; there is no node to ask about."""
    with pytest.raises(NoLocationalPrices, match="single-price energy pool"):
        load_lmp("AESO", "anything", datetime(2026, 1, 1), datetime(2026, 1, 2))


def test_an_unknown_iso_names_the_ones_that_exist():
    with pytest.raises(UnsupportedMarket, match="unknown ISO"):
        load_lmp("WECC", "x", datetime(2026, 1, 1), datetime(2026, 1, 2))


def test_an_iso_that_lacks_a_market_says_which_it_has():
    """SPP has no hourly real-time market, and the error says so."""
    with pytest.raises(UnsupportedMarket, match="does not publish"):
        load_lmp("SPP", "AEC", datetime(2026, 1, 1), datetime(2026, 1, 2), market="RTH")


def test_an_unknown_market_code_is_refused_before_a_real_one_is_tried():
    with pytest.raises(UnsupportedMarket, match="market must be one of"):
        load_lmp("PJM", "WESTERN HUB", datetime(2026, 1, 1), datetime(2026, 1, 2), market="DA")


def test_every_refusal_works_without_the_extra_installed():
    """The argument errors must not depend on gridstatus being importable.

    All four are decidable from the dispatch table alone. Raising ImportError
    instead sends the reader to install a package that would not have fixed
    the call - so the validation runs before the client is constructed, and
    this test is what holds that ordering in place.
    """
    calls = [
        ("AESO", "anything", {}),
        ("WECC", "x", {}),
        ("ERCOT", "HB_WEST", {}),
        ("SPP", "AEC", {"market": "RTH"}),
    ]
    for iso, node, kwargs in calls:
        with pytest.raises((NoLocationalPrices, UnsupportedMarket)):
            load_lmp(iso, node, datetime(2026, 1, 1), datetime(2026, 1, 2), **kwargs)


# ======================================================================
# timestamp conversion
# ======================================================================
def test_local_timestamps_convert_to_utc_exactly():
    """gridstatus hands back the market's own zone; PriceSeries is UTC."""
    pd = pytest.importorskip("pandas")
    local = pd.Series(
        pd.to_datetime(["2026-12-10 00:00", "2026-12-10 01:00"]).tz_localize("US/Eastern")
    )
    got = _to_utc_naive(local)
    assert got[0] == np.datetime64("2026-12-10T05:00:00")
    assert got[1] == np.datetime64("2026-12-10T06:00:00")


def test_naive_timestamps_are_refused_rather_than_assumed_utc():
    """Guessing wrong shifts an entire market by hours."""
    pd = pytest.importorskip("pandas")
    naive = pd.Series(pd.to_datetime(["2026-12-10 00:00"]))
    with pytest.raises(ValueError, match="refusing to assume a zone"):
        _to_utc_naive(naive)


def test_the_fall_back_hour_is_unambiguous_because_the_input_is_aware():
    """The hour ERCOT's local-plus-flag format cannot resolve.

    1 a.m. happens twice on the US fall-back day. A tz-aware input carries the
    offset, so the two map to different UTC hours with no rule to apply.
    """
    pd = pytest.importorskip("pandas")
    aware = pd.Series(
        pd.to_datetime(["2026-11-01 01:00", "2026-11-01 01:00"]).tz_localize(
            "US/Eastern", ambiguous=[True, False]
        )
    )
    got = _to_utc_naive(aware)
    assert got[0] != got[1]
    assert (got[1] - got[0]) == np.timedelta64(1, "h")


# ======================================================================
# the gap grid
# ======================================================================
def test_a_missing_interval_comes_back_as_nan_not_as_an_absence():
    stamps = np.array(
        ["2026-01-01T00:00", "2026-01-01T01:00", "2026-01-01T03:00"], dtype="datetime64[s]"
    )
    values = np.array([10.0, 20.0, 40.0])
    grid, out = _on_a_complete_grid(stamps, values, 60)
    assert grid.size == 4, "the 02:00 interval must appear on the grid"
    assert np.isnan(out[2])
    assert out[0] == 10.0 and out[3] == 40.0


def test_the_grid_reports_its_own_coverage():
    stamps = np.array(["2026-01-01T00:00", "2026-01-01T02:00"], dtype="datetime64[s]")
    grid, out = _on_a_complete_grid(stamps, np.array([1.0, 3.0]), 60)
    series = PriceSeries(timestamps=grid, values=out, interval_minutes=60, iso="X", node="n")
    assert series.coverage() == {
        "intervals": 3,
        "expected": 3,
        "finite": 2,
        "missing": 1,
        "coverage": 0.6667,
    }
    assert series.gaps() == [("2026-01-01T01:00:00", "2026-01-01T01:00:00")]


def test_a_five_minute_market_grids_at_five_minutes():
    stamps = np.array(["2026-01-01T00:00", "2026-01-01T00:15"], dtype="datetime64[s]")
    grid, out = _on_a_complete_grid(stamps, np.array([1.0, 2.0]), 5)
    assert grid.size == 4
    assert np.isnan(out[1]) and np.isnan(out[2])


def test_an_empty_result_passes_through_untouched():
    stamps = np.array([], dtype="datetime64[s]")
    grid, out = _on_a_complete_grid(stamps, np.array([]), 60)
    assert grid.size == 0 and out.size == 0


# ======================================================================
# live
# ======================================================================
# The live tests need the extra as well as a network. Skipping rather than
# failing when it is absent, because a missing optional dependency is not a
# defect in this package and an ImportError here reads as one - the offline
# tests already prove the refusals work without gridstatus installed.
pytestmark_grid = pytest.mark.skipif(
    __import__("importlib.util", fromlist=["util"]).find_spec("gridstatus") is None,
    reason="needs: pip install 'mkt[grid]'",
)


@pytest.mark.live
@pytestmark_grid
def test_nyiso_day_ahead_lands_in_utc():
    """NYISO is keyless, so this is the cheapest real check of the whole path."""
    series = load_lmp(
        "NYISO",
        "N.Y.C.",
        datetime(2026, 12, 10, tzinfo=UTC),
        datetime(2026, 12, 11, tzinfo=UTC),
        market="DAM",
    )
    assert series.iso == "NYISO" and series.market == "DAM"
    assert series.interval_minutes == 60
    assert len(series) >= 24
    # Eastern midnight is 05:00 UTC in December; a series that starts at
    # 00:00 means the conversion was skipped.
    assert series.timestamps[0].astype("datetime64[h]").item().hour == 5
    assert np.isfinite(series.values).any()


@pytest.mark.live
@pytestmark_grid
def test_the_components_decompose_the_total():
    """LMP = energy + congestion + loss, which is what makes basis measurable."""
    window = (datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 11, tzinfo=UTC))
    parts = {
        name: load_lmp("NYISO", "N.Y.C.", *window, market="DAM", component=name)
        for name in ("LMP", "Energy", "Congestion", "Loss")
    }
    total = parts["LMP"].values
    rebuilt = parts["Energy"].values + parts["Congestion"].values + parts["Loss"].values
    finite = np.isfinite(total) & np.isfinite(rebuilt)
    assert finite.any()
    assert np.allclose(total[finite], rebuilt[finite], atol=0.02)


@pytest.mark.live
@pytestmark_grid
def test_spp_goes_through_the_named_method_path():
    series = load_lmp(
        "SPP",
        "AEC",
        datetime(2026, 12, 10, tzinfo=UTC),
        datetime(2026, 12, 11, tzinfo=UTC),
        market="DAM",
    )
    assert series.iso == "SPP"
    assert "get_lmp_day_ahead_hourly" in series.source
    assert len(series) >= 24
