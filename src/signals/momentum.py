"""Momentum filter: 60-day excess return vs KOSPI + 52-week high filter.

Per spec:
- Top 20% by 60-day relative strength vs KOSPI
- OR within -20% of 52-week high (fallback for near-high pullbacks)
"""

import logging
from typing import Any

import pandas as pd
import numpy as np

logger = logging.getLogger("quantamental.signals.momentum")

TRADING_DAYS_YEAR = 252


def compute_excess_return(
    prices: pd.DataFrame,
    kospi_df: pd.DataFrame | None = None,
    window: int = 60,
) -> pd.Series:
    """Compute stock return minus KOSPI return over the window (excess return).

    Args:
        prices: Stock prices with columns code, date, adj_close.
        kospi_df: KOSPI index data with columns date, close.
        window: Lookback window in trading days.

    Returns:
        Series of excess returns indexed by code.
    """
    prices = prices.sort_values(["code", "date"])

    # Compute KOSPI return over the same window
    kospi_return = 0.0
    if kospi_df is not None and not kospi_df.empty:
        kospi_df = kospi_df.sort_values("date")
        recent_kospi = kospi_df["close"].tail(window)
        if len(recent_kospi) >= 2:
            kospi_return = float(recent_kospi.iloc[-1] / recent_kospi.iloc[0] - 1)
    else:
        logger.debug("No KOSPI data for excess return — using absolute return.")

    def _stock_excess(group: pd.DataFrame) -> float:
        if len(group) < 2:
            return 0.0
        recent = group.get("adj_close", group.get("close")).tail(window)
        if len(recent) < 2:
            return 0.0
        stock_return = float(recent.iloc[-1] / recent.iloc[0] - 1)
        return stock_return - kospi_return

    rs = prices.groupby("code").apply(_stock_excess)
    return rs.rename("excess_return")


def compute_near_high_filter(
    prices: pd.DataFrame,
    threshold: float = -0.20,
    lookback: int = TRADING_DAYS_YEAR,
) -> set[str]:
    """Find stocks within threshold of their 52-week (lookback) high.

    Per spec: "52주 신고가 대비 -20% 이내"

    Args:
        prices: Stock prices with columns code, date, adj_close.
        threshold: Maximum decline from 52-week high (e.g., -0.20 = within 20%).
        lookback: Lookback period in trading days.

    Returns:
        Set of stock codes near their 52-week high.
    """
    prices = prices.sort_values(["code", "date"])
    near_high = set()

    for code, group in prices.groupby("code"):
        recent = group.tail(lookback)
        if len(recent) < 2:
            continue
        high = recent.get("adj_close", recent.get("close")).max()
        current = recent.get("adj_close", recent.get("close")).iloc[-1]
        if high > 0:
            decline = (current / high) - 1
            if decline >= threshold:
                near_high.add(code)

    logger.info(f"Near-52w-high filter: {len(near_high)} stocks within {threshold:.0%}")
    return near_high


def filter_top_momentum(
    rs: pd.Series,
    top_pct: float = 0.20,
    min_universe_size: int = 20,
) -> list[str]:
    """Return stock codes in the top N% by excess return."""
    rs = rs.dropna()
    n_stocks = len(rs)

    if n_stocks == 0:
        return []

    n_keep = max(1, int(n_stocks * top_pct))
    effective_pct = top_pct
    if n_keep < min_universe_size:
        effective_pct = min(1.0, min_universe_size / n_stocks)
        n_keep = max(1, int(n_stocks * effective_pct))
        logger.warning(
            f"Small universe ({n_stocks} stocks). "
            f"Relaxing momentum filter from {top_pct:.0%} to {effective_pct:.0%} "
        )

    top_codes = rs.nlargest(n_keep).index.tolist()
    logger.info(f"Momentum filter: {len(top_codes)}/{n_stocks} kept (top {effective_pct:.0%})")
    return top_codes


def apply_momentum_filter(
    df: pd.DataFrame,
    prices: pd.DataFrame,
    config: dict[str, Any],
    kospi_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Filter to only stocks passing momentum AND near-high criteria.

    Per spec: excess return vs KOSPI top 20% OR near 52-week high (-20%).
    """
    momentum_cfg = config.get("signals", {}).get("momentum", {})
    window = momentum_cfg.get("window", 60)
    top_pct = momentum_cfg.get("top_pct", 0.20)
    min_universe_size = momentum_cfg.get("min_universe_size", 20)
    near_high_threshold = momentum_cfg.get("near_high_threshold", -0.20)

    # Spec criterion 1: excess return vs KOSPI, top 20%
    rs = compute_excess_return(prices, kospi_df, window=window)
    momentum_codes = set(filter_top_momentum(rs, top_pct=top_pct, min_universe_size=min_universe_size))

    # Spec criterion 2: near 52-week high (-20% 이내)
    near_high_codes = compute_near_high_filter(prices, threshold=near_high_threshold)

    # Union of both criteria
    selected = momentum_codes | near_high_codes
    filtered_df = df[df["code"].isin(selected)].copy()

    excluded = df["code"].nunique() - filtered_df["code"].nunique()
    logger.info(
        f"Momentum filter: {len(filtered_df['code'].unique())}/{df['code'].nunique()} kept "
        f"(momentum={len(momentum_codes)}, near_high={len(near_high_codes)}, "
        f"overlap={len(momentum_codes & near_high_codes)})"
    )

    return filtered_df
