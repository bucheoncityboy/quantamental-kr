"""Unit tests for momentum filter."""

import pandas as pd
import numpy as np

from src.signals.momentum import (
    compute_excess_return,
    filter_top_momentum,
    apply_momentum_filter,
)


def test_compute_excess_return():
    """60-day RS: (last_price / first_price) - 1."""
    dates = pd.date_range("2025-01-01", periods=65, freq="B")
    df = pd.DataFrame({
        "code": ["A"] * 65,
        "date": dates,
        "adj_close": np.linspace(100, 150, 65),
    })
    rs = compute_excess_return(df, window=60)
    assert "A" in rs.index
    # Started at ~100, ended at ~150 → ~50% return
    assert 0.4 < rs["A"] < 0.6


def test_filter_top_momentum():
    """Top 20% of 10 stocks = 2 stocks."""
    rs = pd.Series(
        [0.5, 0.4, 0.3, 0.2, 0.1, 0.0, -0.1, -0.2, -0.3, -0.4],
        index=[f"S{i}" for i in range(10)],
    )
    top = filter_top_momentum(rs, top_pct=0.20, min_universe_size=2)
    assert len(top) == 2
    assert "S0" in top
    assert "S1" in top


def test_filter_top_momentum_small_universe():
    """Relax filter when universe < min_universe_size."""
    rs = pd.Series(
        [0.1, 0.05, 0.02],
        index=["A", "B", "C"],
    )
    top = filter_top_momentum(rs, top_pct=0.20, min_universe_size=20)
    # 3 stocks, min=20 → filter relaxed to 100%
    assert len(top) == 3


def test_filter_top_momentum_empty():
    """Empty input returns empty list."""
    rs = pd.Series(dtype=float)
    top = filter_top_momentum(rs)
    assert top == []


def test_apply_momentum_filter():
    """Integration: filter cleansed df to top stocks."""
    dates = pd.date_range("2025-01-01", periods=65, freq="B")
    codes = ["A", "B", "C", "D", "E"]
    prices = []
    cleansed = []
    for i, c in enumerate(codes):
        for d in dates:
            prices.append({"code": c, "date": d, "adj_close": 100 + i * 10 + (d - dates[0]).days * 0.1})
            cleansed.append({"code": c, "date": d, "pure_price_return": 0.001})

    prices_df = pd.DataFrame(prices)
    cleansed_df = pd.DataFrame(cleansed)

    config = {"signals": {"momentum": {"window": 60, "top_pct": 0.40, "min_universe_size": 2}}}
    result = apply_momentum_filter(cleansed_df, prices_df, config)

    # Momentum top 40% (2) + near-high filter adds remaining 3 (short 65d history = all near high)
    assert result["code"].nunique() == 5
