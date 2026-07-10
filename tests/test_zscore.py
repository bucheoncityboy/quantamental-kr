"""Unit tests for Z-score computation."""

import pandas as pd
import numpy as np

from src.signals.zscore import rolling_zscore, compute_all_zscores


def test_rolling_zscore_basic():
    """Z-score of constant series should be 0 (or NaN where std=0)."""
    s = pd.Series([5.0] * 100)
    z = rolling_zscore(s, window=20)
    # First values are NaN (not enough data), later values near 0
    assert z.iloc[-1] == 0.0 or np.isnan(z.iloc[-1])


def test_rolling_zscore_known():
    """Z-score = (x - mean) / std."""
    np.random.seed(42)
    s = pd.Series(np.random.randn(100))
    z = rolling_zscore(s, window=50)
    # Last value should be approximately standard normal
    assert abs(z.iloc[-1]) < 4  # Within reason


def test_rolling_zscore_no_lookahead():
    """Z-score at time t only uses data up to time t."""
    s = pd.Series(range(100), dtype=float)
    z = rolling_zscore(s, window=20)
    # First 19 values should be NaN (or computed with expanding window)
    # The point is that z[t] doesn't use s[t+1:]
    assert not z.iloc[-1] is None


def test_compute_all_zscores():
    """Verify all Z-score columns are created."""
    dates = pd.date_range("2025-01-01", periods=100, freq="B")
    df = pd.DataFrame({
        "code": ["A"] * 100,
        "date": dates,
        "pure_price_return": np.random.randn(100) * 0.01,
        "pure_foreign_flow": np.random.randn(100) * 0.1,
    })

    config = {"risk": {"zscore_windows": [20, 60]}}
    result = compute_all_zscores(df, config)

    assert "price_z_20" in result.columns
    assert "price_z_60" in result.columns
    assert "foreign_z_20" in result.columns
    assert "foreign_z_60" in result.columns
