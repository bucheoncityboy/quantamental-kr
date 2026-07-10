"""Black-Litterman model: confidence matrix, regime detection, cash allocation."""

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger("quantamental.risk.bl")


def build_confidence(
    vkospi: float,
    vkospi_percentile: float,
    realized_vol: pd.Series,
    short_trend: pd.Series,
    config: dict[str, Any],
) -> np.ndarray:
    """Build Omega (confidence) matrix from market fear and stock-level signals.

    - VKOSPI spike (> high_percentile) → scale Ω down
    - Low realized vol + declining short interest → scale Ω up for that stock

    Args:
        vkospi: Current VKOSPI value.
        vkospi_percentile: VKOSPI percentile rank (0-1) in historical context.
        realized_vol: Per-stock realized volatility series (indexed by code).
        short_trend: Per-stock short interest trend series (indexed by code).
        config: Full configuration dict.

    Returns:
        Diagonal Omega matrix (n_stocks × n_stocks).
    """
    bl_cfg = config.get("risk", {}).get("black_litterman", {})
    vkospi_high = bl_cfg.get("vkospi_high_percentile", 0.80)
    vol_low = bl_cfg.get("vol_low_percentile", 0.30)

    n_stocks = len(realized_vol)
    omega = np.eye(n_stocks)

    # Market-wide fear: VKOSPI spike reduces confidence
    fear_discount = 1.0
    if vkospi_percentile > vkospi_high:
        fear_discount = 0.5
        logger.info(f"VKOSPI spike detected (percentile={vkospi_percentile:.2f}). Ω scaled down.")
    elif vkospi_percentile > 0.5:
        fear_discount = 0.75

    # Stock-level: low vol + declining short → higher confidence
    for i, code in enumerate(realized_vol.index):
        vol = realized_vol.get(code, 0.02)
        short = short_trend.get(code, 0)

        vol_rank = (
            (realized_vol < vol).mean() if len(realized_vol) > 1 else 0.5
        )

        stock_mult = 1.0
        if vol_rank < vol_low and short < 0:
            stock_mult = 1.5
            logger.debug(f"{code}: low vol + declining short → Ω × 1.5")

        omega[i, i] = fear_discount * stock_mult

    return omega


def detect_regime(
    kospi_return: float,
    vkospi: float,
    config: dict[str, Any],
) -> str:
    """Detect current market regime.

    Args:
        kospi_return: Recent KOSPI return (e.g., 60-day).
        vkospi: Current VKOSPI value.
        config: Full configuration dict.

    Returns:
        'bear', 'high_vol', or 'normal'.
    """
    bl_cfg = config.get("risk", {}).get("black_litterman", {})
    vkospi_high = bl_cfg.get("vkospi_high_percentile", 0.80)

    if kospi_return < -0.10:
        return "bear"
    # Simplified VKOSPI threshold — in production, compare to historical percentile
    if vkospi > 30:
        return "high_vol"
    return "normal"


def allocate_cash(
    weights: dict[str, float],
    confidence_score: float,
    config: dict[str, Any],
) -> dict[str, float]:
    """Force cash allocation when confidence is low.
    Spec: 20~100% cash. zero_candidate → force 100%.
    """
    bl_cfg = config.get("risk", {}).get("black_litterman", {})
    cash_min = bl_cfg.get("cash_min", 0.20)
    cash_max = bl_cfg.get("cash_max", 0.40)

    total_equity = sum(weights.values())
    has_equity = total_equity > 0

    # Zero equity candidates → force 100% cash (spec: 20~100%)
    if not has_equity:
        logger.info("Zero equity candidates — forcing 100% cash allocation.")
        return {"CASH": 1.0}

    if confidence_score < 0.3:
        cash_pct = cash_max
    elif confidence_score < 0.6:
        cash_pct = cash_min + (cash_max - cash_min) * (0.6 - confidence_score) / 0.3
    else:
        cash_pct = 0.0

    if cash_pct > 0:
        scale = (1.0 - cash_pct) / total_equity if total_equity > 0 else 0.0
        weights = {k: v * scale for k, v in weights.items()}
        weights["CASH"] = cash_pct
        logger.info(f"Cash allocation: {cash_pct:.1%} (confidence={confidence_score:.2f})")

    return weights