from io import StringIO

import pytest
from tradebot.data import generate_synthetic_ohlcv, load_ohlcv


def test_synthetic_is_deterministic():
    a, b = generate_synthetic_ohlcv(500, seed=1), generate_synthetic_ohlcv(500, seed=1)
    assert a.equals(b)


def test_ohlc_consistency(ohlcv):
    assert (ohlcv["high"] >= ohlcv[["open", "close"]].max(axis=1)).all()
    assert (ohlcv["low"] <= ohlcv[["open", "close"]].min(axis=1)).all()
    assert len(ohlcv) == 3000


def test_load_rejects_nan_close():
    csv = "timestamp,open,high,low,close,volume\n2024-01-01,1,1,1,,1\n"
    with pytest.raises(ValueError, match="close must be finite"):
        load_ohlcv(StringIO(csv))


def test_load_rejects_duplicate_timestamps():
    csv = (
        "timestamp,open,high,low,close,volume\n"
        "2024-01-01,1,1,1,1,1\n"
        "2024-01-01,1,1,1,1,1\n"
    )
    with pytest.raises(ValueError, match="duplicate timestamps"):
        load_ohlcv(StringIO(csv))
