#!/usr/bin/env python
"""Quantamental Weekly Trading System - CLI.

Commands:
    python main.py sync       Phase 0: Portfolio true-up
    python main.py analyze    Phase 1-3: Collect + Cleanse + Signals
    python main.py report     Phase 4-6: Approval + Optimize + Portfolio Report
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from src.utils.config import load_config, get_log_dir
from src.utils.logging_config import setup_logging


def main() -> None:
    parser = argparse.ArgumentParser(description="Quantamental Weekly Trading System")
    parser.add_argument(
        "command", choices=["sync", "analyze", "report", "dart"],
        help="sync | analyze | report | dart",
    )
    parser.add_argument("--date", type=str, default=None, help="Date YYYYMMDD")
    args = parser.parse_args()

    date = args.date or datetime.now().strftime("%Y%m%d")
    config = load_config()
    log_dir = get_log_dir(config)
    logger = setup_logging(log_dir, date)

    logger.info("=" * 60)
    logger.info(f"Quantamental | command={args.command} | date={date}")
    logger.info("=" * 60)

    try:
        if args.command == "sync":
            from src.phase0_trueup import run_phase0
            result = run_phase0(date, config)
            n = len(result.get("holdings", []))
            logger.info(f"Sync complete: {n} holdings, cash={result.get('cash',0):,.0f}")
            print(f"Portfolio synced: {n} holdings")

        elif args.command == "analyze":
            from src.phase1_ingestion import run_phase1
            from src.phase2_cleansing import run_phase2
            from src.phase3_signals import run_phase3

            r1 = run_phase1(date, config)
            logger.info(f"Phase 1: {r1['toss_price_rows']} price rows collected")

            r2 = run_phase2(date, config)
            logger.info(f"Phase 2: {len(r2)} rows cleansed")

            r3 = run_phase3(date, config)
            n = len(r3)
            signal_path = Path(config.get("paths",{}).get("reports_dir","reports")) / date / "Signal_Report.xlsx"
            logger.info(f"Phase 3: {n} signals -> {signal_path}")

            print()
            print("=" * 60)
            if n == 0:
                print("  No signals this week (normal).")
                print("  Existing positions will be stopped out / matured on report.")
            else:
                print(f"  {n} signals generated.")
                print(f"  Open {signal_path} and mark O/X in the approval column.")
            print(f"  Then run: python main.py report")
            print("=" * 60)
            print()

        elif args.command == "report":
            from src.phase4_approval import run_phase4
            from src.phase5_optimization import run_phase5
            from src.phase6_actionplan import run_phase6

            r4 = run_phase4(date, config)
            logger.info(f"Phase 4: {len(r4)} approved")

            r5 = run_phase5(date, config)
            n = len(r5.get("target_weights", {}))
            logger.info(f"Phase 5: {n} targets, cash={r5.get('cash_allocation',0):.1%}")

            r6 = run_phase6(date, config)
            logger.info(f"Phase 6: {r6}")

            print()
            print("=" * 60)
            print(f"  Portfolio report generated!")
            rd = config.get("paths",{}).get("reports_dir","reports"); print(f"  > {rd}/{date}/Portfolio.xlsx")
            print(f"  > Execute trades in HTS based on the Action Plan sheet.")
            print("=" * 60)
            print()

        elif args.command == "dart":
            from src.phase1_ingestion import load_stock_codes
            from src.api.dart_api import get_dart_client
            from src.utils.io_helpers import write_csv
            from src.utils.config import get_data_dir
            codes = load_stock_codes(config)
            data_dir_str = get_data_dir(config)
            logger.info(f"Running DART blacklist on {len(codes)} stocks (checkpoint every 30)...")
            dart = get_dart_client(config)
            ckpt = str(data_dir_str / "blacklist_checkpoint.csv")
            result = dart.filter_blacklist(codes, years=3, checkpoint_path=ckpt, checkpoint_interval=30)
            write_csv(result, data_dir_str / "blacklist.csv")
            try:
                import os; os.remove(ckpt)
            except Exception:
                pass
            logger.info(f"DART done: {len(result)} stocks blacklisted")
            print(f"Blacklist updated: {len(result)} stocks flagged")
            print(f"Saved to data/blacklist.csv")

    except Exception as e:
        logger.error(f"Failed: {e}", exc_info=True)
        sys.exit(1)

    logger.info("Done.")


if __name__ == "__main__":
    main()
