"""CAISO OASIS.

The offline tests hold down the parsing traps. The live test is marked
and deselectable, but it is here on purpose: a data package whose fetch
is never exercised is tested everywhere except where it breaks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from mkt import caiso


class TestWindows:
    def test_a_year_is_split_under_the_oasis_cap(self):
        """OASIS rejects much beyond a month, so a year has to arrive in
        pieces and the pieces have to cover it exactly once."""
        start = datetime(2024, 1, 1, tzinfo=UTC)
        end = datetime(2025, 1, 1, tzinfo=UTC)
        spans = list(caiso._windows(start, end))
        assert spans[0][0] == start
        assert spans[-1][1] == end
        for (_, a), (b, _) in zip(spans, spans[1:], strict=False):
            assert a == b, "windows must tile without gap or overlap"
        assert all((b - a) <= timedelta(days=caiso.MAX_SPAN_DAYS) for a, b in spans)


class TestParsing:
    def test_a_blank_price_is_nan_not_zero(self):
        """Zero is a real clearing price. Treating an absent one as zero
        puts free energy in a backtest."""
        assert np.isnan(caiso._parse(""))
        assert caiso._parse("0") == 0.0
        assert caiso._parse("-12.5") == -12.5

    def test_the_stamp_is_utc_whatever_it_is_given(self):
        local = datetime(2024, 7, 1, 12, tzinfo=UTC)
        assert caiso._stamp(local).endswith("-0000")


class TestAncillaryRegion:
    def test_the_default_region_is_the_one_that_clears(self):
        """AS_CAISO, AS_SP26 and AS_NP26 answer with structural zeros -
        they are reporting aggregates, not procurement regions - so a
        stack built on them prices ancillary at exactly nothing."""
        assert caiso.DEFAULT_AS_REGION == "AS_CAISO_EXP"


@pytest.mark.live
class TestLive:
    def test_a_day_of_day_ahead_price_comes_back_whole(self, tmp_path):
        from mkt import Cache

        s = caiso.load_lmp(
            "TH_NP15_GEN-APND",
            datetime(2024, 1, 15, tzinfo=UTC),
            datetime(2024, 1, 16, tzinfo=UTC),
            cache=Cache(tmp_path),
        )
        assert s.iso == "CAISO"
        assert s.interval_minutes == 60
        assert len(s.values) == 24, "a day is 24 hourly intervals"
        cov = s.coverage()
        assert cov["coverage"] == 1.0, f"no silent holes in a settled day: {cov}"
        assert cov["missing"] == 0
        assert np.nanmax(s.values) < 10_000, "a sane price range"

    def test_the_cache_means_the_second_call_does_not_fetch(self, tmp_path):
        from mkt import Cache

        c = Cache(tmp_path)
        args = (
            "TH_NP15_GEN-APND",
            datetime(2024, 1, 15, tzinfo=UTC),
            datetime(2024, 1, 16, tzinfo=UTC),
        )
        first = caiso.load_lmp(*args, cache=c)
        import time

        t0 = time.perf_counter()
        second = caiso.load_lmp(*args, cache=c)
        assert time.perf_counter() - t0 < 1.0, "a cache hit should not hit OASIS"
        assert np.allclose(first.values, second.values, equal_nan=True)
