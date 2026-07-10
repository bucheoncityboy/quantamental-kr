"""Phase 2: Risk Model / Sector Neutralization — OLS cleansing."""

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from src.risk.neutralizer import neutralize_universe
from src.utils.config import get_data_dir
from src.utils.io_helpers import read_csv_safe, write_csv, glob_latest

logger = logging.getLogger("quantamental.phase2")


def run_phase2(date: str, config: dict[str, Any]) -> pd.DataFrame:
    """Run sector/market neutralization and output cleansed data.

    Args:
        date: Date string YYYYMMDD.
        config: Full configuration dict.

    Returns:
        Cleansed DataFrame with pure_price_return and pure_foreign_flow.
    """
    data_dir = get_data_dir(config)
    raw_dir = data_dir / "raw"
    cleansed_dir = data_dir / "cleansed"
    cleansed_dir.mkdir(parents=True, exist_ok=True)

    # Load input artifacts
    blacklist_path = data_dir / "blacklist.csv"
    blacklist_df = (
        read_csv_safe(blacklist_path)
        if blacklist_path.exists()
        else pd.DataFrame(columns=["code", "name", "reason"])
    )

    # Load latest price data (accumulate from multiple days if available)
    price_files = sorted(raw_dir.glob("toss_prices_*.csv"))
    if not price_files:
        raise FileNotFoundError("No toss_prices_*.csv found in data/raw/")

    price_dfs = []
    for pf in price_files:
        try:
            price_dfs.append(read_csv_safe(pf))
        except Exception as e:
            logger.warning(f"Failed to read {pf}: {e}")
    price_df = pd.concat(price_dfs, ignore_index=True).drop_duplicates(
        subset=["code", "date"]
    )

    # Load sector ETF prices
    etf_path = glob_latest(raw_dir, "toss_sector_etf", "csv")
    if etf_path is None:
        sector_etf_df = pd.DataFrame(columns=["code","name","sector","date","adj_close"])
        logger.warning("Skipping sector ETF data - file not found")
    else:
        sector_etf_df = read_csv_safe(etf_path)

    # Load supply data
    supply_path = glob_latest(raw_dir, "krx_supply", "csv")
    if supply_path is None:
        supply_df = pd.DataFrame(columns=["code","name","foreign_ownership_pct","foreign_net_buy","foreign_exhaustion_rate"])
        logger.warning("Skipping supply data - file not found")
    else:
        supply_df = read_csv_safe(supply_path)

    # Load sector mapping
    sector_map_path = glob_latest(raw_dir, "sector_mapping", "csv")
    sector_mapping_df = (
        read_csv_safe(sector_map_path)
        if sector_map_path
        else pd.DataFrame(columns=["code", "name", "sector_code", "sector_name"])
    )

    # Run neutralization
    cleansed_df = neutralize_universe(
        price_df=price_df,
        sector_etf_df=sector_etf_df,
        supply_df=supply_df,
        sector_mapping_df=sector_mapping_df,
        blacklist_df=blacklist_df,
        config=config,
    )

    if cleansed_df.empty:
        raise RuntimeError("No stocks survived neutralization. Aborting Phase 2.")

    # Write output
    output_path = cleansed_dir / f"cleansed_data_{date}.csv"
    write_csv(cleansed_df, output_path)
    logger.info(f"Cleansed data written to {output_path}")

    return cleansed_df
