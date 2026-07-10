"""3-tier rule engine for signal generation."""

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger("quantamental.signals.rules")


def apply_rules(df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
    """Apply 3-tier signal generation rules.

    Tier 1 (Divergence): price_z_20 < -1.5 AND foreign_z_20 > 1.0
        → weight=3x, hold=15d, stop=-10%
    Tier 2 (Futures Basis): basis_z > 1.0
        → weight=2x, hold=10d, stop=-8%
    Tier 3 (Inverse Sentiment): inverse_z > 2.0
        → weight=1x, hold=7d, stop=-5%

    Priority: Tier 1 > Tier 2 > Tier 3 — no double-counting.
    Each stock can only have ONE signal (the highest-priority match).

    Args:
        df: DataFrame with Z-score columns (price_z_20, foreign_z_20, etc.)
            and market indicators (basis_z, inverse_z).
        config: Full configuration dict.

    Returns:
        DataFrame of candidate signals with columns:
        code, name, signal_type, weight, holding_days, stop_loss_pct,
        price_z, foreign_z, basis_z, inverse_z
    """
    signals_cfg = config.get("signals", {})

    div_cfg = signals_cfg.get("divergence", {})
    basis_cfg = signals_cfg.get("basis", {})
    inv_cfg = signals_cfg.get("inverse", {})

    candidates = []

    # Get the latest date row per stock for signal evaluation
    latest = df.sort_values("date").groupby("code").tail(1).copy()

    for _, row in latest.iterrows():
        code = row.get("code", "")
        name = row.get("name", code)

        zw = config.get("risk",{}).get("zscore_windows",[20,60])[0]; price_z = float(row.get(f"price_z_{zw}", row.get("price_z_20", 0)) or 0)
        foreign_z = float(row.get(f"foreign_z_{zw}", row.get("foreign_z_20", 0)) or 0)
        basis_z = float(row.get("basis_z", 0) or 0)
        inverse_z = float(row.get("inverse_z", 0) or 0)
        # Skip stocks with NaN Z-scores (insufficient data)
        if pd.isna(price_z) and pd.isna(foreign_z):
            continue

        # Tier 1: Divergence (highest priority)
        if (
            price_z < div_cfg.get("price_z_threshold", -1.5)
            and foreign_z > div_cfg.get("foreign_z_threshold", 1.0)
        ):
            candidates.append({
                "code": code,
                "name": name,
                "signal_type": "divergence",
                "weight": div_cfg.get("weight", 3),
                "holding_days": div_cfg.get("holding_days", 15),
                "stop_loss_pct": div_cfg.get("stop_loss_pct", -0.10),
                "price_z": price_z,
                "foreign_z": foreign_z,
                "basis_z": basis_z,
                "inverse_z": inverse_z,
            })
            continue  # Skip lower tiers for this stock

        # Tier 2: Futures Basis
        if basis_z > basis_cfg.get("basis_z_threshold", 1.0):
            candidates.append({
                "code": code,
                "name": name,
                "signal_type": "basis",
                "weight": basis_cfg.get("weight", 2),
                "holding_days": basis_cfg.get("holding_days", 10),
                "stop_loss_pct": basis_cfg.get("stop_loss_pct", -0.08),
                "price_z": price_z,
                "foreign_z": foreign_z,
                "basis_z": basis_z,
                "inverse_z": inverse_z,
            })
            continue

        # Tier 3: Inverse Sentiment
        if inverse_z > inv_cfg.get("inverse_z_threshold", 2.0):
            candidates.append({
                "code": code,
                "name": name,
                "signal_type": "inverse",
                "weight": inv_cfg.get("weight", 1),
                "holding_days": inv_cfg.get("holding_days", 7),
                "stop_loss_pct": inv_cfg.get("stop_loss_pct", -0.05),
                "price_z": price_z,
                "foreign_z": foreign_z,
                "basis_z": basis_z,
                "inverse_z": inverse_z,
            })

    result = pd.DataFrame(candidates)

    if result.empty:
        logger.info("No signals generated this week.")
        return result

    # Sort by weight (highest priority first)
    result = result.sort_values("weight", ascending=False).reset_index(drop=True)

    tier_counts = result["signal_type"].value_counts().to_dict()
    logger.info(
        f"Signals generated: {len(result)} total — "
        + ", ".join(f"{k}: {v}" for k, v in tier_counts.items())
    )
    return result
