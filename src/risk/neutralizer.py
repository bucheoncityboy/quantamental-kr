"""Risk model: OLS rolling regression for sector/market neutralization."""

import logging
from typing import Any
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

logger = logging.getLogger("quantamental.risk.neutralizer")


def ols_rolling_residual(
    stock_returns: pd.Series,
    market_returns: pd.Series,
    sector_returns: pd.Series,
    window: int = 60,
) -> pd.Series:
    """Compute rolling OLS residuals: stock ~ market + sector.

    For each rolling window of `window` observations, regress stock returns
    on market and sector returns, then extract the residual for the last
    observation in the window. This avoids look-ahead bias.

    Args:
        stock_returns: Daily returns for a single stock (indexed by date).
        market_returns: Daily KOSPI index returns (same date index).
        sector_returns: Daily sector ETF returns (same date index).
        window: Rolling window size in trading days.

    Returns:
        Series of residuals (pure_price_return), same index as inputs.
        NaN for the first (window - 1) observations.
    """
    # Align all series to the same index
    df = pd.DataFrame({
        "stock": stock_returns,
        "market": market_returns,
        "sector": sector_returns,
    }).dropna()

    if len(df) < window:
        logger.warning(
            f"Insufficient data for OLS: {len(df)} rows < window={window}"
        )
        return pd.Series(np.nan, index=stock_returns.index)

    residuals = pd.Series(np.nan, index=df.index, dtype=float)

    for i in range(window - 1, len(df)):
        window_data = df.iloc[i - window + 1 : i + 1]
        y = window_data["stock"].values
        X = window_data[["market", "sector"]].values
        X = sm.add_constant(X)

        try:
            model = sm.OLS(y, X).fit()
            # Residual for the last observation in the window
            residuals.iloc[i] = model.resid[-1]
        except Exception as e:
            logger.debug(f"OLS failed at index {df.index[i]}: {e}")
            residuals.iloc[i] = np.nan

    # Reindex to original input index
    return residuals.reindex(stock_returns.index)


def compute_pure_foreign_flow(
    foreign_ownership: pd.Series,
) -> pd.Series:
    """Compute period-over-period change in foreign ownership percentage.

    Args:
        foreign_ownership: Series of foreign ownership percentages indexed by date.

    Returns:
        Series of period-over-period changes (pure_foreign_flow).
    """
    return foreign_ownership.diff()


def neutralize_universe(
    price_df: pd.DataFrame,
    sector_etf_df: pd.DataFrame,
    supply_df: pd.DataFrame,
    sector_mapping_df: pd.DataFrame,
    blacklist_df: pd.DataFrame,
    config: dict[str, Any],
) -> pd.DataFrame:
    """Run full sector/market neutralization on the universe.

    Args:
        price_df: Adjusted prices (code, name, date, adj_close).
        sector_etf_df: Sector ETF prices (code, name, sector, date, adj_close).
        supply_df: Foreign supply data (code, foreign_ownership_pct, ...).
        sector_mapping_df: Sector classification (code, sector_name).
        blacklist_df: Blacklisted stocks to exclude.
        config: Full configuration dict.

    Returns:
        DataFrame with columns: code, name, sector, date,
        pure_price_return, pure_foreign_flow
    """
    ols_window = config.get("risk", {}).get("ols_window", 60)
    # Adaptive: use min of configured window and available data (minus buffer)
    max_dates = price_df.groupby("code").size().max()
    ols_window = min(ols_window, max(10, max_dates - 5))
    logger.info(f"OLS window: {ols_window} (config=60, max_data={max_dates})")

    # Remove blacklisted stocks
    if not blacklist_df.empty:
        blacklist_codes = set(blacklist_df["code"].tolist())
        price_df = price_df[~price_df["code"].isin(blacklist_codes)]
        logger.info(f"Removed {len(blacklist_codes)} blacklisted stocks.")

    # Compute daily returns from adjusted prices
    price_df = price_df.sort_values(["code", "date"])
    price_col = "adj_close" if "adj_close" in price_df.columns else "close"; price_df["return"] = price_df.groupby("code")[price_col].pct_change()

    # Compute KOSPI returns from real index data (if available), fall back to equal-weighted proxy
    kospi_paths = sorted(Path(config.get("paths",{}).get("data_dir","data")).glob("raw/kospi_index_*.csv"))
    if kospi_paths:
        kospi_df = pd.concat([pd.read_csv(p) for p in kospi_paths], ignore_index=True)
        kospi_df = kospi_df.drop_duplicates(subset="date").sort_values("date")
        kospi_df["kospi_return"] = kospi_df["close"].pct_change()
        market_returns = kospi_df.set_index("date")["kospi_return"].rename("market")
        logger.info(f"Using real KOSPI index returns ({len(kospi_df)} candles)")
    else:
        market_returns = price_df.groupby("date")["return"].mean().rename("market")
        logger.warning("No KOSPI index data found. Using equal-weighted proxy.")

    # Map stocks to sectors
    if not sector_mapping_df.empty:
        code_to_sector = dict(zip(
            sector_mapping_df["code"], sector_mapping_df["sector"]
        ))
    else:
        code_to_sector = {}

    # Compute sector ETF returns
    sector_etf_df = sector_etf_df.sort_values(["code", "date"])
    etf_col = "adj_close" if "adj_close" in sector_etf_df.columns else "close"; sector_etf_df["return"] = sector_etf_df.groupby("code")[etf_col].pct_change()

    # Build sector return lookup: date x sector → return
    sector_returns_map = {}
    if not sector_etf_df.empty:
        for _, row in sector_etf_df.iterrows():
            sector_returns_map.setdefault(row["date"], {})[row["sector"]] = row["return"]

    # Load per-stock foreign data (pykrx: ownership + net buy)
    _foreign_ownership = {}
    _foreign_netbuy = {}
    nav_paths = sorted(Path(config.get("paths",{}).get("data_dir","data")).glob("raw/foreign_ownership_*.csv"))
    if nav_paths:
        nav_df = pd.concat([pd.read_csv(p) for p in nav_paths], ignore_index=True)
        if not nav_df.empty:
            for _, row in nav_df.iterrows():
                code = str(row.get("code","")).zfill(6)
                if "foreign_ownership_pct" in nav_df.columns:
                    _foreign_ownership[code] = float(row.get("foreign_ownership_pct", 0))
                if "foreign_net_buy" in nav_df.columns:
                    _foreign_netbuy[code] = float(row.get("foreign_net_buy", 0))
            logger.info(f"Per-stock foreign data: {len(_foreign_ownership)} ownership, {len(_foreign_netbuy)} net buy")

    # Fallback: market-level foreign flow proxy (Toss investor trading)
    _foreign_proxy = None
    foreign_paths = sorted(Path(config.get("paths",{}).get("data_dir","data")).glob("raw/foreign_flow_*.csv"))
    if foreign_paths:
        ff_df = pd.concat([pd.read_csv(p) for p in foreign_paths], ignore_index=True)
        if not ff_df.empty and "foreign_net_buy" in ff_df.columns:
            ff_df = ff_df.drop_duplicates(subset="date").sort_values("date")
            _foreign_proxy = ff_df.set_index("date")["foreign_net_buy"].diff()
            if not _foreign_netbuy:
                logger.info(f"Using market-level foreign proxy ({len(ff_df)} days)")

    # Neutralize each stock
    all_rows = []
    stock_codes = price_df["code"].unique()

    for code in stock_codes:
        stock_data = price_df[price_df["code"] == code].drop_duplicates(subset="date").set_index("date")
        stock_name = stock_data["name"].iloc[0] if "name" in stock_data.columns else code
        sector = code_to_sector.get(code, "기타")

        if len(stock_data) < ols_window:
            logger.debug(f"Skipping {code}: {len(stock_data)} days < {ols_window}")
            continue

        # Build sector return series for this stock
        sector_ret_series = pd.Series(
            [sector_returns_map.get(d, {}).get(sector, 0.0) for d in stock_data.index],
            index=stock_data.index,
        )

        # Align market returns
        market_aligned = market_returns.reindex(stock_data.index)

        # OLS neutralization
        residuals = ols_rolling_residual(
            stock_data["return"],
            market_aligned,
            sector_ret_series,
            window=ols_window,
        )

        # Foreign flow
        # Foreign flow: per-stock net buy (pykrx) > market proxy > zero
        code6 = str(code).zfill(6)
        if code6 in _foreign_netbuy:
            foreign_flow = pd.Series(_foreign_netbuy[code6], index=stock_data.index)
        elif _foreign_proxy is not None:
            foreign_flow = _foreign_proxy.reindex(stock_data.index).fillna(0)
        else:
            foreign_flow = pd.Series(0.0, index=stock_data.index)

        for date_idx in stock_data.index:
            all_rows.append({
                "code": code,
                "name": stock_name,
                "sector": sector,
                "date": date_idx,
                "pure_price_return": (
                    float(residuals.get(date_idx, np.nan))
                    if not pd.isna(residuals.get(date_idx, np.nan))
                    else np.nan
                ),
                "pure_foreign_flow": float(foreign_flow.get(date_idx, 0.0)),
            })

    result = pd.DataFrame(all_rows)
    if result.empty:
        logger.warning("Neutralization produced no valid stocks (insufficient history).")
    else:
        logger.info(
            f"Neutralization complete: {len(result)} rows, "
            f"{result['code'].nunique()} stocks."
        )
    return result
