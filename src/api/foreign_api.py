"""Foreign ownership data — pykrx only (KRX login required).

Provides per-stock foreign ownership ratio and net buy volume.
Requires KRX_ID and KRX_PW environment variables.
"""

import logging
import os
from typing import Any

import pandas as pd

logger = logging.getLogger("quantamental.api.foreign")


class ForeignOwnershipAPI:
    """Per-stock foreign data via pykrx."""

    def __init__(self, config: dict[str, Any]):
        from dotenv import load_dotenv
        load_dotenv()

        krx_id = os.getenv("KRX_ID", "")
        krx_pw = os.getenv("KRX_PW", "")

        if not krx_id or not krx_pw:
            raise RuntimeError(
                "KRX_ID and KRX_PW required in .env for pykrx foreign data."
            )

        os.environ["KRX_ID"] = krx_id
        os.environ["KRX_PW"] = krx_pw

        from pykrx import stock
        self._stock = stock
        logger.info("Foreign data: pykrx (KRX login)")

    def get_foreign_ownership(
        self, codes: list[str], date: str = ""
    ) -> pd.DataFrame:
        """Get per-stock foreign ownership ratio + net buy.

        Args:
            codes: Stock codes (6-digit).
            date: YYYYMMDD. Defaults to latest business day.

        Returns:
            DataFrame: code, foreign_ownership_pct, foreign_net_buy, foreign_change
        """
        if not date:
            from datetime import datetime
            date = datetime.now().strftime("%Y%m%d")

        # Foreign exhaustion rates (ownership %)
        kospi = self._stock.get_exhaustion_rates_of_foreign_investment(date, "KOSPI")
        kosdaq = self._stock.get_exhaustion_rates_of_foreign_investment(date, "KOSDAQ")
        all_df = pd.concat([kospi, kosdaq])

        all_df["code"] = all_df.index.astype(str).str.zfill(6)

        # 소진율 column = foreign ownership percentage
        pct_col = [c for c in all_df.columns if "소진" in c]
        if not pct_col:
            logger.warning("No exhaustion rate column found.")
            all_df["foreign_ownership_pct"] = 0.0
        else:
            all_df["foreign_ownership_pct"] = all_df[pct_col[0]] / 100

        # Foreign net buy (1-week window)
        from datetime import datetime, timedelta
        end_dt = datetime.strptime(date, "%Y%m%d")
        start_dt = end_dt - timedelta(days=7)

        try:
            net_kospi = self._stock.get_market_net_purchases_of_equities_by_ticker(
                start_dt.strftime("%Y%m%d"), date, "KOSPI", "외국인"
            )
            net_kosdaq = self._stock.get_market_net_purchases_of_equities_by_ticker(
                start_dt.strftime("%Y%m%d"), date, "KOSDAQ", "외국인"
            )
            net_all = pd.concat([net_kospi, net_kosdaq])
            net_all["code"] = net_all.index.astype(str).str.zfill(6)

            net_col = [c for c in net_all.columns if "순매수" in c]
            if net_col:
                net_map = dict(zip(net_all["code"], net_all[net_col[0]]))
                all_df["foreign_net_buy"] = all_df["code"].map(net_map).fillna(0)
            else:
                all_df["foreign_net_buy"] = 0
        except Exception as e:
            logger.warning(f"Net buy fetch failed: {e}")
            all_df["foreign_net_buy"] = 0

        all_df["foreign_change"] = 0.0

        # Filter to requested universe
        target = [str(c).zfill(6) for c in codes]
        result = all_df[all_df["code"].isin(target)][
            ["code", "foreign_ownership_pct", "foreign_net_buy", "foreign_change"]
        ].reset_index(drop=True)

        logger.info(
            f"pykrx foreign: {len(result)}/{len(codes)} stocks, "
            f"avg={result['foreign_ownership_pct'].mean():.1%}"
        )
        return result


def get_foreign_client(config: dict[str, Any]) -> ForeignOwnershipAPI:
    return ForeignOwnershipAPI(config)
