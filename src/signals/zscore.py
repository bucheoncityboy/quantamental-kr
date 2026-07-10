"""Rolling Z-score computation without look-ahead bias."""

import logging
from typing import Any

import pandas as pd
import numpy as np
from scipy import stats

logger = logging.getLogger("quantamental.signals.zscore")


def rolling_zscore(series: pd.Series, window: int) -> pd.Series:
    """Compute rolling Z-score: (x - rolling_mean) / rolling_std.

    Uses expanding window for the first (window-1) observations
    to avoid NaN-heavy output while still preventing look-ahead bias.

    Args:
        series: Input data series.
        window: Rolling window size.

    Returns:
        Z-score series, same index as input.
    """
    rolling_mean = series.rolling(window=window, min_periods=max(2, window // 4)).mean()
    rolling_std = series.rolling(window=window, min_periods=max(2, window // 4)).std(ddof=0)  # match scipy.stats

    z = (series - rolling_mean) / rolling_std.replace(0, np.nan)
    return z


def compute_all_zscores(
    df: pd.DataFrame, config: dict[str, Any]
) -> pd.DataFrame:
    """Compute all Z-scores for the cleansed DataFrame.

    Computes 20-day and 60-day rolling Z-scores for:
    - pure_price_return → price_z_20, price_z_60
    - pure_foreign_flow → foreign_z_20, foreign_z_60

    Args:
        df: Cleansed DataFrame with code, date, pure_price_return, pure_foreign_flow.
        config: Full configuration dict.

    Returns:
        DataFrame with Z-score columns added (one row per stock per date).
    """
    zscore_windows = config.get("risk", {}).get("zscore_windows", [20, 60])
    df = df.sort_values(["code", "date"]).copy()

    result_frames = []

    for code, group in df.groupby("code"):
        group = group.set_index("date").sort_index()

        for w in zscore_windows:
            if "pure_price_return" in group.columns:
                group[f"price_z_{w}"] = rolling_zscore(
                    group["pure_price_return"], w
                )
            if "pure_foreign_flow" in group.columns:
                group[f"foreign_z_{w}"] = rolling_zscore(
                    group["pure_foreign_flow"], w
                )

        group = group.reset_index()
        result_frames.append(group)

    result = pd.concat(result_frames, ignore_index=True)
    logger.info(
        f"Z-scores computed: {len(result)} rows, "
        f"{result['code'].nunique()} stocks, windows={zscore_windows}"
    )
    return result
