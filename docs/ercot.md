# ERCOT

Present, with the same shapes as CAISO, and behind an API key the public
endpoint now requires.

```python
from mkt.ercot import ErcotCredentials

creds = ErcotCredentials.from_env()   # ERCOT_API_KEY, ERCOT_SUBSCRIPTION_KEY
```

`from_env` raises `CredentialsRequired` naming the variables it wanted, rather
than failing somewhere inside `urllib` with a 401 and no explanation of which
of the two keys was missing.

## Two parsing traps

### Hour-ending, not hour-beginning

ERCOT labels an interval by the hour it *ends*. Hour-ending 1 is midnight to
1 a.m.; **hour-ending 24 is the last hour of its day, not the first hour of the
next.** Off-by-one here shifts an entire series by an hour, which survives
every sanity check anyone usually runs — the mean is right, the shape is right,
and the forecast is simply worse than it should be.

The parser accepts the three spellings the feed actually uses — `1`, `0100`
and `01:00` — and resolves them to the same interval. `0100` is the one that
bites: read as an integer it is hour one hundred.

### The repeated fall-back hour

On the day daylight saving ends, 1 a.m. happens twice and ERCOT publishes both
with the same local label, separated only by a DST flag. The flag is read. A
loader that ignores it silently keeps one of the two and discards the other.

## Testing position

The parsers are tested. **The request path is tested nowhere**, because the
account that would exercise it does not have a key. That is the honest state of
this module and it is stated here rather than left for somebody to discover
when a fetch returns an empty frame.

Anyone with ERCOT credentials who runs it should expect to find something.
