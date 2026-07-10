"""Phase 1: API Ingestion — KRX (primary prices) + Toss (balance/KOSPI) + DART + Naver.

KRX daily trading replaces Toss candles: 350 stocks in 2 API calls, not 350.
"""

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from src.api.dart_api import get_dart_client
from src.api.krx_api import get_krx_client
from src.api.toss_api import get_toss_client
from src.api.foreign_api import get_foreign_client
from src.utils.config import get_data_dir
from src.utils.io_helpers import write_csv

logger = logging.getLogger("quantamental.phase1")


def load_stock_codes(config: dict[str, Any]) -> list[str]:
    """Load universe stock codes from KRX (KOSPI 200 + KOSDAQ 150), with config fallback."""
    try:
        from src.api.krx_api import get_krx_client
        krx = get_krx_client(config)
        today = datetime.now().strftime("%Y%m%d")
        supply = krx.get_supply(today)
        kospi = supply[supply["market"] == "KOSPI"].dropna(subset=["market_cap"]).nlargest(200, "market_cap")
        kosdaq = supply[supply["market"] == "KOSDAQ"].dropna(subset=["market_cap"]).nlargest(150, "market_cap")
        codes = list(dict.fromkeys(list(kospi["code"].unique()) + list(kosdaq["code"].unique())))
        logger = logging.getLogger("quantamental.phase1")
        logger.info(f"KRX universe: {len(codes)} stocks (KOSPI 200 + KOSDAQ 150)")
        return codes
    except Exception as e:
        logger = logging.getLogger("quantamental.phase1")
        logger.warning(f"KRX universe failed: {e}. Using config fallback.")
        return list(config.get("universe", {}).get("default_codes", ["005930", "000660"]))
def run_phase1(date: str, config: dict[str, Any]) -> dict[str, Any]:
    """Collect daily data. KRX is primary for prices; Toss for balance/KOSPI."""
    data_dir = get_data_dir(config)
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    history_dir = data_dir / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "blacklist_updated": False,
        "krx_price_rows": 0,
        "krx_supply_rows": 0,
        "krx_short_rows": 0,
        "krx_index_rows": 0,
        "sector_mapping_rows": 0,
        "toss_price_rows": 0,
        "market_cap_rows": 0,
        "foreign_ownership_rows": 0,
    }

    krx = get_krx_client(config)
    toss = get_toss_client(config)

    # ── Universe: KRX top 350 by market cap ─────────────────
    try:
        supply = krx.get_supply(date)
        kospi = supply[supply["market"] == "KOSPI"].dropna(subset=["market_cap"]).nlargest(200, "market_cap")
        kosdaq = supply[supply["market"] == "KOSDAQ"].dropna(subset=["market_cap"]).nlargest(150, "market_cap")
        universe_df = pd.concat([kospi, kosdaq])
        stock_codes = list(kospi["code"].unique()) + list(kosdaq["code"].unique())
        logger.info(f"KRX universe: {len(stock_codes)} stocks (KOSPI 200 + KOSDAQ 150)")
    except Exception as e:
        logger.warning(f"KRX universe failed: {e}. Using config fallback.")
        stock_codes = list(config.get("universe", {}).get("default_codes", ["005930", "000660"]))
        universe_df = pd.DataFrame()

    # ── KRX Price History (accumulated) ─────────────────────
    candles_count = config.get("data", {}).get("candles_count", 80)
    try:
        today = datetime.strptime(date, "%Y%m%d")
        all_prices = []

        # Load existing history
        hist_files = sorted(history_dir.glob("krx_prices_*.csv"))
        if hist_files:
            existing = pd.concat([pd.read_csv(f) for f in hist_files], ignore_index=True)
            last_date = existing["date"].max() if not existing.empty else ""
            logger.info(f"Loaded KRX price history: {len(existing)} rows, last date={last_date}")

        # Fetch missing dates (max 5 new dates per run to avoid rate limiting)
        MAX_NEW_DATES = 20
        dates_to_fetch = []
        for i in range(candles_count):
            d = (today - timedelta(days=i)).strftime("%Y%m%d")
            hist_file = history_dir / f"krx_prices_{d}.csv"
            if not hist_file.exists():
                dates_to_fetch.append(d)
                if len(dates_to_fetch) >= MAX_NEW_DATES:
                    break

        if dates_to_fetch:
            logger.info(f"Fetching KRX prices for {len(dates_to_fetch)} new dates (accumulating over time)...")
            for i, d in enumerate(sorted(dates_to_fetch)):
                try:
                    time.sleep(0.1)
                    kospi_day = krx.get_kospi_daily(d)
                    kosdaq_day = krx.get_kosdaq_daily(d)
                    day_df = pd.concat([kospi_day, kosdaq_day], ignore_index=True)

                    # Filter to universe
                    day_df = day_df[day_df["code"].isin(stock_codes)]

                    if not day_df.empty:
                        write_csv(day_df, history_dir / f"krx_prices_{d}.csv")
                        if (i + 1) % 20 == 0:
                            logger.info(f"  KRX prices: {i+1}/{len(dates_to_fetch)} dates fetched")
                except Exception as e:
                    logger.debug(f"KRX prices {d} failed: {e}")
                    continue

        # Build complete price DataFrame
        for f in sorted(history_dir.glob("krx_prices_*.csv")):
            try:
                all_prices.append(pd.read_csv(f))
            except Exception:
                pass

        if all_prices:
            price_df = pd.concat(all_prices, ignore_index=True)
            write_csv(price_df, raw_dir / f"toss_prices_{date}.csv"); result["toss_price_rows"] = len(price_df); result["krx_price_rows"] = len(price_df)
            result["toss_price_rows"] = len(price_df); result["krx_price_rows"] = len(price_df)
            logger.info(f"KRX prices: {len(price_df)} rows, {price_df['code'].nunique()} stocks")
    except Exception as e:
        logger.warning(f"KRX price history failed: {e}")

    # ── KRX Market Indicators (basis, inverse, VKOSPI) ───────
    try:
        time.sleep(0.1)
        idx_df = krx.get_krx_index(date)
        if not idx_df.empty:
            write_csv(idx_df, history_dir / f"krx_index_{date}.csv")
            result["krx_index_rows"] = len(idx_df)

        time.sleep(0.1)
        fut_df = krx.get_futures_daily(date)
        if not fut_df.empty:
            write_csv(fut_df, history_dir / f"krx_futures_{date}.csv")

        time.sleep(0.1)
        etf_df = krx.get_etf_daily(date)
        if not etf_df.empty:
            write_csv(etf_df, history_dir / f"krx_etf_{date}.csv")

        logger.info(f"KRX market indicators accumulated")
    except Exception as e:
        logger.warning(f"KRX market indicators failed: {e}")

    # ── KRX Supply + Sector ─────────────────────────────────
    try:
        supply.to_csv(raw_dir / f"krx_supply_{date}.csv", index=False)
        result["krx_supply_rows"] = len(supply)
        logger.info(f"KRX supply: {len(supply)} stocks")
    except Exception:
        pass

    try:
        time.sleep(0.1)
        sector_df = krx.get_sector_classification(date)
        if not sector_df.empty:
            write_csv(sector_df, raw_dir / f"sector_mapping_{date}.csv")
            result["sector_mapping_rows"] = len(sector_df)
    except Exception:
        pass

    # ── Toss: KOSPI index + Foreign flow ────────────────────
    try:
        kospi_df = toss.get_index_candles("KOSPI", days=candles_count)
        if not kospi_df.empty:
            write_csv(kospi_df, raw_dir / f"kospi_index_{date}.csv")

        foreign_df = toss.get_investor_trading("KOSPI", days=candles_count)
        if not foreign_df.empty:
            write_csv(foreign_df, raw_dir / f"foreign_flow_{date}.csv")
    except Exception as e:
        logger.warning(f"Toss market data failed: {e}")

    # ── Per-stock foreign ownership ─────────────────────────
    try:
        foreign = get_foreign_client(config)
        fdf = foreign.get_foreign_ownership(stock_codes, date)
        if not fdf.empty:
            write_csv(fdf, raw_dir / f"foreign_ownership_{date}.csv")
            result["foreign_ownership_rows"] = len(fdf)
            logger.info(f"Foreign ownership: {len(fdf)} stocks")
    except Exception as e:
        logger.warning(f"Foreign ownership failed: {e}")

    # ── DART: Quarterly blacklist ───────────────────────────
    try:
        dart = get_dart_client(config)
        today_dt = datetime.strptime(date, "%Y%m%d")
        qm = config.get("data", {}).get("quarter_start_months", [1, 4, 7, 10])
        qd = config.get("data", {}).get("quarter_start_max_day", 7)
        is_quarter_start = today_dt.month in qm and today_dt.day <= qd

        if is_quarter_start or not (data_dir / "blacklist.csv").exists():
            logger.info("Running DART blacklist update (with checkpoint)...")
            if stock_codes:
                ckpt = str(data_dir / "blacklist_checkpoint.csv")
                blacklist_df = dart.filter_blacklist(
                    stock_codes, years=3,
                    checkpoint_path=ckpt, checkpoint_interval=30,
                )
                write_csv(blacklist_df, data_dir / "blacklist.csv")
                # Clean up checkpoint on success
                import os
                try:
                    os.remove(ckpt)
                except Exception:
                    pass
                result["blacklist_updated"] = True
                logger.info(f"Blacklist: {len(blacklist_df)} stocks flagged.")
    except Exception as e:
        logger.warning(f"DART failed: {e}")

    # ── Toss: Market cap from stock info ────────────────────
    try:
        mcap_df = toss.get_market_cap(stock_codes)
        if not mcap_df.empty:
            write_csv(mcap_df, raw_dir / f"market_cap_{date}.csv")
            result["market_cap_rows"] = len(mcap_df)
    except Exception:
        pass

    # ── Data Collection Summary Excel ───────────────────────
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        wb = Workbook()
        ws = wb.active
        ws.title = "Data Status"
        ws["A1"] = "Data Collection Report"
        ws["A1"].font = Font(name="맑은 고딕", bold=True, size=14, color="1F4E79")

        headers = ["Source", "Type", "Rows", "Status"]
        for j, h in enumerate(headers, 1):
            c = ws.cell(row=3, column=j, value=h)
            c.font = Font(name="맑은 고딕", bold=True, size=10, color="FFFFFF")
            c.fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")

        rows_data = [
            ("KRX", "Price History (350 stocks)", result["krx_price_rows"], "Active"),
            ("KRX", "Supply", result["krx_supply_rows"], "Active"),
            ("KRX", "Market Indicators", result["krx_index_rows"], "Active"),
            ("KRX", "Sector (WICS)", result["sector_mapping_rows"], "Active"),
            ("KRX", "Short Interest", result["krx_short_rows"], "Not available"),
            ("Toss", "KOSPI Index", "80 candles", "Active"),
            ("Toss", "Foreign Flow (market)", "80 days", "Active"),
            ("Toss", "Market Cap", result["market_cap_rows"], "Active"),
            ("Naver/pykrx", "Foreign Ownership", result["foreign_ownership_rows"], "Active"),
            ("DART", "Blacklist", "Quarterly", "Active"),
        ]

        for i, (src, dtype, rows, status) in enumerate(rows_data):
            r = 4 + i
            for j, v in enumerate([src, dtype, str(rows), status], 1):
                ws.cell(row=r, column=j, value=v).font = Font(name="맑은 고딕", size=10)
            fill = PatternFill(start_color="C6EFCE" if "Active" in status else "FFC7CE", end_color="C6EFCE" if "Active" in status else "FFC7CE", fill_type="solid")
            ws.cell(row=r, column=4).fill = fill

        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 30
        ws.column_dimensions["C"].width = 18
        ws.column_dimensions["D"].width = 20

        rd = config.get("paths", {}).get("reports_dir", "reports")
        p = Path(rd) / date
        p.mkdir(parents=True, exist_ok=True)
        wb.save(str(p / "Data_Collection.xlsx"))
    except Exception as e:
        logger.debug(f"Data report skipped: {e}")

    if result["krx_price_rows"] == 0:
        raise RuntimeError("No price data collected. Check KRX API access.")

    return result
