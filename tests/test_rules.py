"""Unit tests for 3-tier rule engine."""

import pandas as pd
import numpy as np

from src.signals.rules import apply_rules


def _make_config():
    return {
        "signals": {
            "divergence": {
                "price_z_threshold": -1.5,
                "foreign_z_threshold": 1.0,
                "weight": 3,
                "holding_days": 15,
                "stop_loss_pct": -0.10,
            },
            "basis": {
                "basis_z_threshold": 1.0,
                "weight": 2,
                "holding_days": 10,
                "stop_loss_pct": -0.08,
            },
            "inverse": {
                "inverse_z_threshold": 2.0,
                "weight": 1,
                "holding_days": 7,
                "stop_loss_pct": -0.05,
            },
        }
    }


def test_tier1_divergence():
    """Price Z < -1.5 AND Foreign Z > 1.0 triggers divergence."""
    df = pd.DataFrame([{
        "code": "A", "name": "StockA", "date": "2025-01-01",
        "price_z_20": -2.0, "foreign_z_20": 1.5,
        "basis_z": 0.0, "inverse_z": 0.0,
    }])
    result = apply_rules(df, _make_config())
    assert len(result) == 1
    assert result["signal_type"].iloc[0] == "divergence"
    assert result["weight"].iloc[0] == 3


def test_tier2_basis():
    """Basis Z > 1.0 triggers basis signal (when divergence doesn't)."""
    df = pd.DataFrame([{
        "code": "B", "name": "StockB", "date": "2025-01-01",
        "price_z_20": 0.0, "foreign_z_20": 0.0,
        "basis_z": 1.5, "inverse_z": 0.0,
    }])
    result = apply_rules(df, _make_config())
    assert len(result) == 1
    assert result["signal_type"].iloc[0] == "basis"
    assert result["weight"].iloc[0] == 2


def test_tier3_inverse():
    """Inverse Z > 2.0 triggers inverse signal (when others don't)."""
    df = pd.DataFrame([{
        "code": "C", "name": "StockC", "date": "2025-01-01",
        "price_z_20": 0.0, "foreign_z_20": 0.0,
        "basis_z": 0.5, "inverse_z": 2.5,
    }])
    result = apply_rules(df, _make_config())
    assert len(result) == 1
    assert result["signal_type"].iloc[0] == "inverse"
    assert result["weight"].iloc[0] == 1


def test_priority_tier1_beats_tier2():
    """When both Tier 1 and Tier 2 conditions are met, Tier 1 wins."""
    df = pd.DataFrame([{
        "code": "D", "name": "StockD", "date": "2025-01-01",
        "price_z_20": -2.0, "foreign_z_20": 1.5,
        "basis_z": 1.5, "inverse_z": 0.0,
    }])
    result = apply_rules(df, _make_config())
    assert len(result) == 1
    assert result["signal_type"].iloc[0] == "divergence"


def test_no_signal():
    """No conditions met → no candidates."""
    df = pd.DataFrame([{
        "code": "E", "name": "StockE", "date": "2025-01-01",
        "price_z_20": 0.0, "foreign_z_20": 0.0,
        "basis_z": 0.0, "inverse_z": 0.0,
    }])
    result = apply_rules(df, _make_config())
    assert len(result) == 0


def test_boundary_values():
    """Boundary: exactly at threshold should not trigger."""
    df = pd.DataFrame([{
        "code": "F", "name": "StockF", "date": "2025-01-01",
        "price_z_20": -1.5, "foreign_z_20": 1.0,
        "basis_z": 1.0, "inverse_z": 2.0,
    }])
    result = apply_rules(df, _make_config())
    # price_z < -1.5 is strict, so -1.5 should NOT trigger
    # basis_z > 1.0 is strict, so 1.0 should NOT trigger
    # inverse_z > 2.0 is strict, so 2.0 should NOT trigger
    assert len(result) == 0
