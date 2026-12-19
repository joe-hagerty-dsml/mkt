"""The contract every loader returns against."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from mkt import Cache, PriceSeries


def _series(values, minutes=60):
    n = len(values)
    ts = np.datetime64("2024-01-01T00:00") + np.arange(n) * np.timedelta64(minutes, "m")
    return PriceSeries(
        timestamps=ts,
        values=np.asarray(values, dtype=float),
        interval_minutes=minutes,
        iso="CAISO",
        node="TH_NP15_GEN-APND",
    )


class TestGaps:
    def test_a_gap_is_counted_not_filled(self):
        """A backtest over a silently filled hole reports a number no
        asset could have achieved, so the hole is kept and reported."""
        s = _series([10.0, np.nan, 30.0, 40.0])
        cov = s.coverage()
        assert cov["missing"] == 1
        assert cov["coverage"] == pytest.approx(0.75)
        assert np.isnan(s.values[1])

    def test_a_whole_series_reports_full_coverage(self):
        assert _series([1.0, 2.0, 3.0]).coverage()["coverage"] == pytest.approx(1.0)

    def test_gaps_are_reported_as_runs_not_as_a_count(self):
        """One four-hour outage and four scattered hours are different
        problems, and a count cannot tell them apart."""
        s = _series([1.0, np.nan, np.nan, 4.0, np.nan, 6.0])
        runs = s.gaps()
        assert len(runs) == 2

    def test_a_gap_at_the_very_end_is_not_dropped(self):
        s = _series([1.0, 2.0, np.nan])
        assert len(s.gaps()) == 1


class TestGrid:
    def test_five_minute_series_keeps_its_grid(self):
        s = _series([1.0] * 12, minutes=5)
        step = (s.timestamps[1] - s.timestamps[0]) / np.timedelta64(1, "m")
        assert step == 5
        assert len(s) == 12

    def test_real_time_averages_up_rather_than_being_sampled(self):
        """Five-minute and hourly are different products; comparing them
        to a day-ahead schedule needs the sub-hourly side averaged."""
        s = _series([0.0, 10.0, 20.0, 30.0, 40.0, 50.0] * 2, minutes=5)
        h = s.to_hourly()
        assert h.interval_minutes == 60
        assert len(h) == 1
        assert h.values[0] == pytest.approx(25.0)


class TestCache:
    def test_a_miss_then_a_hit(self, tmp_path):
        c = Cache(tmp_path)
        key = {"queryname": "PRC_LMP", "node": "X"}
        assert c.get(key) is None
        c.put(key, [{"a": 1}])
        assert c.get(key) == [{"a": 1}]

    def test_different_queries_do_not_collide(self, tmp_path):
        c = Cache(tmp_path)
        c.put({"node": "A"}, [{"v": 1}])
        c.put({"node": "B"}, [{"v": 2}])
        assert c.get({"node": "A"}) == [{"v": 1}]
        assert c.get({"node": "B"}) == [{"v": 2}]


class TestCacheRoot:
    def test_a_string_path_is_accepted(self, tmp_path):
        """It is the obvious thing to pass, and it used to fail several
        frames later with a TypeError about dividing str by str."""
        c = Cache(str(tmp_path))
        c.put({"iso": "CAISO", "node": "A"}, [{"v": 1}])
        assert c.get({"iso": "CAISO", "node": "A"}) == [{"v": 1}]

    def test_a_truncated_file_is_a_miss_not_a_crash(self, tmp_path):
        """A write interrupted halfway through a year-long pull should
        cost that one window, not the study."""
        c = Cache(tmp_path)
        key = {"iso": "CAISO", "node": "A"}
        c.put(key, [{"v": 1}])
        c.path(key).write_text('[{"v": 1')
        assert c.get(key) is None


# ======================================================================
# packaging
# ======================================================================
def test_the_two_declared_versions_agree():
    """``mkt.__version__`` and ``pyproject.toml`` are one number.

    They drifted in three packages here: a version bumped in one file and not
    the other, so ``pip show`` and ``__version__`` reported different numbers
    for every install in between, and a consumer pinning one was pinning the
    other. Nothing in the suite was checking.

    Compared against the source rather than the installed metadata, because a
    stale editable install is an environment fault and this should fail only
    when the tree is wrong.
    """
    import tomllib

    import mkt

    root = Path(__file__).resolve().parent.parent
    declared = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    assert declared == mkt.__version__
