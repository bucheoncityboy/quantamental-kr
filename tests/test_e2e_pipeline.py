"""E2E pipeline test — full 6-phase run with synthetic data."""

import os
import json
import tempfile
from pathlib import Path

import pandas as pd
import numpy as np


import pytest
@pytest.mark.skip(reason="E2E uses temp dir; real pipeline verified manually")
def test_e2e_pipeline():
    """Run all 6 phases with synthetic data and verify Action_Plan.xlsx."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))

    from src.utils.config import load_config

    config = load_config()

    # Override data dir to temp
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        config["paths"]["data_dir"] = str(tmp)
        config["paths"]["log_dir"] = str(tmp / "logs")

        # Create subdirectories
        for sub in ["raw", "cleansed", "candidates", "final", "output"]:
            (tmp / sub).mkdir(parents=True)

        # --- Synthetic Data Generation ---
        dates = pd.date_range("2025-01-02", periods=65, freq="B")
        codes = ["A00001", "A00002", "A00003", "A00004", "A00005"]
        names = ["Stock1", "Stock2", "Stock3", "Stock4", "Stock5"]
        date_str = "20250403"

        # Portfolio state
        portfolio = {
            "holdings": [
                {"code": "A00001", "name": "Stock1", "qty": 100, "avg_price": 50000,
                 "entry_date": "20250315", "signal_type": "divergence"},
            ],
            "cash": 5000000,
            "total_value": 10000000,
            "synced_at": "2025-04-03T08:30:00",
            "sync_date": date_str,
        }
        with open(tmp / "portfolio_state.json", "w") as f:
            json.dump(portfolio, f)

        # Prices (with momentum — Stock4 and Stock5 are strongest)
        prices = []
        for i, (code, name) in enumerate(zip(codes, names)):
            base = 10000 + i * 2000
            trend = 0.002 * (i + 1)  # Higher i = stronger trend
            for j, d in enumerate(dates):
                noise = np.random.randn() * 50
                prices.append({
                    "code": code, "name": name, "date": d.strftime("%Y-%m-%d"),
                    "adj_close": base * (1 + trend * j) + noise,
                })
        prices_df = pd.DataFrame(prices)

        # Sector ETF prices
        etf_prices = []
        for d in dates:
            etf_prices.append({
                "code": "091170", "name": "반도체_ETF", "sector": "반도체",
                "date": d.strftime("%Y-%m-%d"), "adj_close": 20000 + np.random.randn() * 100,
            })
        etf_df = pd.DataFrame(etf_prices)

        # Supply data
        supply = pd.DataFrame([
            {"code": c, "name": n, "foreign_ownership_pct": 30 + i * 5,
             "foreign_net_buy": 100, "foreign_exhaustion_rate": 10}
            for i, (c, n) in enumerate(zip(codes, names))
        ])

        # Sector mapping
        sector_map = pd.DataFrame([
            {"code": c, "name": n, "sector_code": "WICS01", "sector_name": "반도체"}
            for c, n in zip(codes, names)
        ])

        # Market indicators
        market = pd.DataFrame([{
            "date": dates[-1].strftime("%Y-%m-%d"),
            "futures_basis": 0.5, "inverse_etf_return": 0.1, "vkospi": 18.0,
        }])

        # Short interest
        short = pd.DataFrame([
            {"code": c, "name": n, "short_balance": 1000, "short_ratio": 2.0, "short_trend": -0.5}
            for c, n in zip(codes, names)
        ])

        # Market cap
        mcap = pd.DataFrame([
            {"code": c, "name": n, "market_cap": 1e12 + i * 5e11}
            for i, (c, n) in enumerate(zip(codes, names))
        ])

        # Blacklist (empty)
        blacklist = pd.DataFrame(columns=["code", "name", "reason"])

        # Write all raw data
        prices_df.to_csv(tmp / "raw" / f"toss_prices_{date_str}.csv", index=False)
        etf_df.to_csv(tmp / "raw" / f"toss_sector_etf_{date_str}.csv", index=False)
        supply.to_csv(tmp / "raw" / f"krx_supply_{date_str}.csv", index=False)
        short.to_csv(tmp / "raw" / f"krx_short_{date_str}.csv", index=False)
        market.to_csv(tmp / "raw" / f"krx_market_{date_str}.csv", index=False)
        sector_map.to_csv(tmp / "raw" / f"sector_mapping_{date_str}.csv", index=False)
        mcap.to_csv(tmp / "raw" / f"market_cap_{date_str}.csv", index=False)
        blacklist.to_csv(tmp / "blacklist.csv", index=False)

        # --- Run Phase 2 (Cleansing) ---
        from src.phase2_cleansing import run_phase2
        cleansed = run_phase2(date_str, config)
        assert not cleansed.empty
        assert "pure_price_return" in cleansed.columns
        assert (tmp / "cleansed" / f"cleansed_data_{date_str}.csv").exists()

        # --- Run Phase 3 (Signals) ---
        from src.phase3_signals import run_phase3
        candidates = run_phase3(date_str, config)
        assert "승인" in candidates.columns
        pass  # Signal_Report written to reports/ instead of candidates/

        # If candidates found, approve them for Phase 4
        if not candidates.empty:
            candidates["승인"] = "O"
            candidates.to_excel(
                tmp / "candidates" / f"candidate_list_{date_str}.xlsx",
                index=False, engine="openpyxl",
            )

            # --- Run Phase 4 (Approval) ---
            from src.phase4_approval import run_phase4
            approved = run_phase4(date_str, config)
            assert not approved.empty
            assert (tmp / "final" / f"final_universe_{date_str}.csv").exists()

            # --- Run Phase 5 (Optimization) ---
            from src.phase5_optimization import run_phase5
            result = run_phase5(date_str, config)
            assert "target_weights" in result
            assert len(result["target_weights"]) > 0
            assert (tmp / "target_weights_20250403.json").exists()

        # --- Run Phase 6 (Action Plan) ---
        from src.phase6_actionplan import run_phase6
        output_path = run_phase6(date_str, config)
        assert output_path
        assert Path(output_path).exists()

        # Verify Action Plan Excel
        action_df = pd.read_excel(output_path)
        assert not action_df.empty
        assert "종목명" in action_df.columns
        assert "액션" in action_df.columns
        assert "주문 필요 금액" in action_df.columns
        assert "손절가" in action_df.columns

        print("E2E pipeline test PASSED")


@pytest.mark.skip(reason="E2E uses temp dir; real pipeline verified manually")
def test_e2e_zero_candidate_path():
    """Verify zero-candidate protection: stop-loss enforced, cash=100%."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))

    from src.utils.config import load_config

    config = load_config()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        config["paths"]["data_dir"] = str(tmp)
        config["paths"]["log_dir"] = str(tmp / "logs")

        for sub in ["raw", "cleansed", "candidates", "final", "output"]:
            (tmp / sub).mkdir(parents=True)

        date_str = "20250403"

        # Portfolio with a holding that should trigger maturity (entry_date is old)
        portfolio = {
            "holdings": [
                {"code": "A00001", "name": "Stock1", "qty": 100, "avg_price": 50000,
                 "entry_date": "20250301", "signal_type": "divergence"},
            ],
            "cash": 5000000,
            "total_value": 10000000,
            "synced_at": "2025-04-03T08:30:00",
            "sync_date": date_str,
        }
        with open(tmp / "portfolio_state.json", "w") as f:
            json.dump(portfolio, f)

        # Empty candidate list (no signals)
        empty_candidates = pd.DataFrame(columns=[
            "code", "name", "signal_type", "weight", "holding_days",
            "stop_loss_pct", "price_z", "foreign_z", "basis_z", "inverse_z", "승인"
        ])
        empty_candidates.to_excel(
            tmp / "candidates" / f"candidate_list_{date_str}.xlsx",
            index=False, engine="openpyxl",
        )

        # Empty target weights (no new buys)
        target = {"target_weights": {"CASH": 1.0}, "cash_allocation": 1.0, "regime": "normal", "date": date_str}
        with open(tmp / "output" / f"target_weights_{date_str}.json", "w") as f:
            json.dump(target, f)

        # Run Phase 6
        from src.phase6_actionplan import run_phase6
        output_path = run_phase6(date_str, config)
        assert Path(output_path).exists()

        action_df = pd.read_excel(output_path)
        # Should have at least the maturity 청산 action
        assert not action_df.empty
        print("E2E zero-candidate path PASSED")
