"""Phase 5: Black-Litterman Portfolio Optimization."""

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.risk.black_litterman import build_confidence, detect_regime, allocate_cash
from src.utils.config import get_data_dir
from src.utils.io_helpers import read_csv_safe, write_json, glob_latest

logger = logging.getLogger("quantamental.phase5")


def run_phase5(date: str, config: dict[str, Any]) -> dict[str, Any]:
    """Run Black-Litterman optimization and output target weights.

    Args:
        date: Date string YYYYMMDD.
        config: Full configuration dict.

    Returns:
        {
            "target_weights": {"005930": 0.15, "000660": 0.10, "CASH": 0.25, ...},
            "cash_allocation": 0.25,
            "regime": "bear" | "high_vol" | "normal",
        }
    """
    data_dir = get_data_dir(config)
    final_dir = data_dir / "final"
    cleansed_dir = data_dir / "cleansed"
    raw_dir = data_dir / "raw"
    rd = config.get("paths",{}).get("reports_dir","reports"); output_dir = Path(rd)
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    bl_cfg = config.get("risk", {}).get("black_litterman", {})
    cov_window = bl_cfg.get("cov_window", 60)

    # Load final universe
    final_path = glob_latest(final_dir, "final_universe", "csv")
    if final_path is None:
        raise FileNotFoundError("No final_universe_*.csv found in data/final/")
    final_df = read_csv_safe(final_path)

    if final_df.empty:
        # Zero candidates - produce 100% cash portfolio
        logger.info("Final universe is empty. Producing 100% cash portfolio.")
        result = {
            "target_weights": {"CASH": 1.0},
            "cash_allocation": 1.0,
            "regime": "normal",
            "date": date,
        }
        rd = config.get("paths",{}).get("reports_dir","reports"); output_path = Path(rd) / date / "target_weights.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(result, output_path)
        logger.info(f"Zero-candidate weights written to {output_path}")
        return result

    stock_codes = final_df["code"].tolist()
    logger.info(f"Final universe: {len(stock_codes)} stocks.")

    # Load cleansed data for returns
    cleansed_path = glob_latest(cleansed_dir, "cleansed_data", "csv")
    if cleansed_path is None:
        raise FileNotFoundError("No cleansed_data_*.csv found.")
    cleansed_df = read_csv_safe(cleansed_path)

    # Load market cap data
    mcap_path = glob_latest(raw_dir, "market_cap", "csv")
    market_caps: dict[str, float] = {}
    if mcap_path:
        mcap_df = read_csv_safe(mcap_path)
        market_caps = dict(zip(mcap_df["code"], mcap_df["market_cap"]))
        logger.info(f"Market cap data loaded for {len(market_caps)} stocks.")

    # Load VKOSPI from accumulated KRX history
    vkospi = config.get("risk",{}).get("black_litterman",{}).get("default_vkospi", 15.0)
    try:
        history_dir = get_data_dir(config) / "history"
        idx_files = sorted(history_dir.glob("krx_index_*.csv"))
        if idx_files:
            idx_all = pd.concat([pd.read_csv(f) for f in idx_files], ignore_index=True)
            vol_rows = idx_all[idx_all["index_name"].str.contains("변동성|VKOSPI|volatil", case=False, na=False)]
            if not vol_rows.empty:
                vkospi = float(vol_rows["close"].iloc[-1])
                logger.info(f"VKOSPI: {vkospi:.2f} ({len(idx_files)} days history)")
    except Exception as e:
        logger.warning(f"VKOSPI history failed: {e}. Using default {vkospi}.")

    # Load short interest data
    short_path = glob_latest(raw_dir, "krx_short", "csv")
    short_df = pd.DataFrame()
    if short_path:
        short_df = read_csv_safe(short_path)

    # Build return matrix for the final universe stocks
    returns_data = {}
    for code in stock_codes:
        stock_returns = cleansed_df[cleansed_df["code"] == code]
        if not stock_returns.empty:
            stock_returns = stock_returns.sort_values("date")
            vals = stock_returns["pure_price_return"].dropna().tail(cov_window).values; returns_data[code] = vals if len(vals) > 0 else np.array([])

    if not returns_data:
        logger.warning("No return data for final universe stocks. Using equal weights.")
        n = len(stock_codes)
        target_weights = {code: 1.0 / n for code in stock_codes}
    else:
        # Align returns to same length
        min_len = min(len(v) for v in returns_data.values())
        aligned_codes = [c for c, v in returns_data.items() if len(v) >= min_len]

        if len(aligned_codes) < 2:
            logger.warning("Only 1 stock with sufficient data. Assigning 100%.")
            target_weights = {aligned_codes[0]: 1.0}
        else:
            return_matrix = np.column_stack([
                returns_data[c][-min_len:] for c in aligned_codes
            ])

            # Per spec: include Cash as an asset in BL optimization
            # Cash: zero return, zero volatility, infinite liquidity
            cash_return = np.zeros(len(return_matrix))
            return_matrix = np.column_stack([return_matrix, cash_return])
            all_codes = aligned_codes + ["CASH"]
            cash_weight = 0.05  # 5% prior cash allocation
            logger.info(f"BL optimization: {len(aligned_codes)} stocks + CASH included as asset")

            # Market-cap prior weights (with cash allocation)
            total_mcap = sum(market_caps.get(c, 1.0) for c in aligned_codes)
            equity_priors = [market_caps.get(c, 1.0) / total_mcap for c in aligned_codes]
            # Scale equity priors to make room for cash
            eq_scale = (1.0 - cash_weight)
            prior_weights = np.array([p * eq_scale for p in equity_priors] + [cash_weight])

            # Expected returns (daily scale) — cash = 0
            raw_returns = return_matrix.mean(axis=0)
            raw_returns[-1] = 0.0  # cash has zero expected return
            expected_returns = raw_returns

            # ── Signal-based views: amplify expected returns by signal tier ──
            # Tier weight (3x/2x/1x) scales the expected return above market-implied
            signal_map: dict[str, float] = {}
            # Match codes regardless of zero-padding or Korean/English column names
            code_col = "code" if "code" in final_df.columns else "종목코드"
            if code_col in final_df.columns or "signal_type" in final_df.columns:
                for _, row in final_df.iterrows():
                    raw_code = str(row.get(code_col, row.get("code", "")))
                    code6 = raw_code.zfill(6) if raw_code else ""
                    wt = float(row.get("weight", row.get("가중치", 1)))
                    if code6 and code6 != "000000":
                        signal_map[code6] = wt
                logger.info(f"Signal views loaded for {len(signal_map)} stocks: {signal_map}")

            # Apply signal boost (tier_weight * bl_view_boost)
            TRADING_DAYS = 252; view_boost = config.get("signals",{}).get("bl_view_boost", 0.01) / TRADING_DAYS  # daily scale
            signal_views = expected_returns.copy()
            for i, code in enumerate(all_codes):
                code6 = str(code).zfill(6)
                tier_wt = signal_map.get(code6, signal_map.get(code, 0))
                if tier_wt > 0:
                    boost = tier_wt * view_boost
                    signal_views[i] += boost
                    logger.info(f"  {code6}: tier={tier_wt}x, view=+{boost:.2%} -> {signal_views[i]:.4f}")
            # Compute realized volatility per stock
            realized_vol = pd.Series(
                {c: return_matrix[:, i].std() for i, c in enumerate(all_codes)}
            )

            # Get short interest trends
            short_trend = pd.Series(0.0, index=all_codes)
            if not short_df.empty:
                for code in aligned_codes:
                    match = short_df[short_df["code"] == code]
                    if not match.empty:
                        short_trend[code] = float(match["short_trend"].iloc[0])

            # Build confidence matrix
            vkospi_pct = 0.5  # simplified
            omega = build_confidence(
                vkospi=vkospi,
                vkospi_percentile=vkospi_pct,
                realized_vol=realized_vol,
                short_trend=short_trend,
                config=config,
            )

            # Try PyPortfolioOpt, fall back to simple weighted allocation
            try:
                from pypfopt import black_litterman, risk_models
                from pypfopt.black_litterman import BlackLittermanModel

                S = risk_models.sample_cov(pd.DataFrame(
                    return_matrix, columns=all_codes
                ))

                # Market-implied risk aversion
                delta = config.get("risk",{}).get("black_litterman",{}).get("risk_aversion", 2.5)
                base_boost = config.get("signals",{}).get("bl_view_boost", 0.01)

                bl = BlackLittermanModel(
                    S,
                    pi=delta * S @ prior_weights,
                    absolute_views=pd.Series(
                        signal_views,
                        index=all_codes,
                    ),
                    omega=omega,
                )

                bl_weights = bl.bl_weights()
                target_weights = bl_weights.to_dict() if hasattr(bl_weights, 'to_dict') else dict(zip(all_codes, bl_weights))
                # Remove CASH from target_weights (Phase 6 adds its own cash handling)
                target_weights.pop("CASH", None)

                logger.info(f"PyPortfolioOpt BL optimization successful: {len(target_weights)} weights.")
            except Exception as e:
                logger.warning(f"PyPortfolioOpt failed ({e}). Falling back to market-cap weights.")
                target_weights = dict(zip(aligned_codes, prior_weights.tolist()))

    # Detect regime and compute confidence
    regime = detect_regime(
        kospi_return=0.0,  # simplified
        vkospi=vkospi,
        config=config,
    )

    confidence_score = 0.65  # normal regime = higher confidence
    if regime == "bear":
        confidence_score = 0.25
    elif regime == "high_vol":
        confidence_score = 0.35

    # Apply cash allocation
    target_weights = allocate_cash(target_weights, confidence_score, config)

    # Apply regime amplification
    if regime == "bear":
        # Scale down equity weights by 50% more (bear caution)
        scale = config.get("risk",{}).get("black_litterman",{}).get("bear_scale", 0.5)
        equity_sum = sum(v for k, v in target_weights.items() if k != "CASH")
        cash_weight = target_weights.get("CASH", 0.0)
        new_cash = cash_weight + equity_sum * (1 - scale)
        target_weights = {
            k: (v * scale if k != "CASH" else new_cash)
            for k, v in target_weights.items()
        }
        logger.info(f"Bear regime: equity weights scaled by {scale:.0%}.")

    elif regime == "high_vol":
        scale = config.get("risk",{}).get("black_litterman",{}).get("high_vol_scale", 0.6)
        equity_sum = sum(v for k, v in target_weights.items() if k != "CASH")
        cash_weight = target_weights.get("CASH", 0.0)
        new_cash = cash_weight + equity_sum * (1 - scale)
        target_weights = {
            k: (v * scale if k != "CASH" else new_cash)
            for k, v in target_weights.items()
        }
        logger.info(f"High vol regime: equity weights scaled by {scale:.0%}.")

    # Build result
    result = {
        "target_weights": target_weights,
        "cash_allocation": target_weights.get("CASH", 0.0),
        "regime": regime,
        "date": date,
    }

    # Persist target weights
    rd = config.get("paths",{}).get("reports_dir","reports"); output_path = Path(rd) / date / "target_weights.json"; output_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(result, output_path)
    logger.info(
        f"Target weights written to {output_path} "
        f"({len(target_weights)} allocations, regime={regime})"
    )

    return result
