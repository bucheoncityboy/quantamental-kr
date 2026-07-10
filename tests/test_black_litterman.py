"""Unit tests for Black-Litterman model components."""

import numpy as np
import pandas as pd

from src.risk.black_litterman import build_confidence, detect_regime, allocate_cash


def _make_config():
    return {
        "risk": {
            "black_litterman": {
                "cov_window": 60,
                "vkospi_high_percentile": 0.80,
                "vol_low_percentile": 0.30,
                "cash_min": 0.20,
                "cash_max": 0.40,
            }
        }
    }


def test_build_confidence_normal():
    """Normal market: Omega ≈ identity."""
    realized_vol = pd.Series([0.02, 0.025, 0.03], index=["A", "B", "C"])
    short_trend = pd.Series([0.0, 0.0, 0.0], index=["A", "B", "C"])
    omega = build_confidence(
        vkospi=15.0, vkospi_percentile=0.5,
        realized_vol=realized_vol, short_trend=short_trend,
        config=_make_config(),
    )
    assert omega.shape == (3, 3)
    # All diagonal values should be positive
    assert np.all(np.diag(omega) > 0)


def test_build_confidence_fear():
    """VKOSPI spike reduces confidence."""
    realized_vol = pd.Series([0.02, 0.03], index=["A", "B"])
    short_trend = pd.Series([0.0, 0.0], index=["A", "B"])
    omega = build_confidence(
        vkospi=30.0, vkospi_percentile=0.90,
        realized_vol=realized_vol, short_trend=short_trend,
        config=_make_config(),
    )
    # Fear discount = 0.5
    assert np.diag(omega)[0] <= 0.5


def test_detect_regime_bear():
    assert detect_regime(kospi_return=-0.15, vkospi=20.0, config=_make_config()) == "bear"


def test_detect_regime_normal():
    assert detect_regime(kospi_return=0.05, vkospi=15.0, config=_make_config()) == "normal"


def test_allocate_cash_low_confidence():
    """Low confidence → max cash."""
    weights = {"A": 0.6, "B": 0.4}
    result = allocate_cash(weights, confidence_score=0.2, config=_make_config())
    assert "CASH" in result
    assert result["CASH"] == 0.40


def test_allocate_cash_high_confidence():
    """High confidence → no forced cash."""
    weights = {"A": 0.6, "B": 0.4}
    result = allocate_cash(weights, confidence_score=0.8, config=_make_config())
    assert result.get("CASH", 0.0) == 0.0


def test_allocate_cash_rescales_equity():
    """Equity weights are rescaled after cash allocation."""
    weights = {"A": 0.6, "B": 0.4}
    result = allocate_cash(weights, confidence_score=0.2, config=_make_config())
    # Total should be ~1.0 (cash + equity)
    assert abs(sum(result.values()) - 1.0) < 0.001
