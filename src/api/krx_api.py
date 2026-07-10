"""KRX Open API client — verified against actual spec.

Base URL: https://data-dbg.krx.co.kr/svc/apis/
Auth: AUTH_KEY header
All endpoints use GET with basDd (YYYYMMDD) parameter.

Endpoints:
- /sto/stk_bydd_trd     KOSPI daily trading
- /sto/ksq_bydd_trd     KOSDAQ daily trading
- /idx/krx_dd_trd       KRX index series (VKOSPI, etc.)
- /drv/fut_bydd_trd     Futures daily trading
- /etp/etf_bydd_trd     ETF daily trading
- /sto/stk_isu_base_info KOSPI stock info (WICS sector)
- /sto/ksq_isu_base_info KOSDAQ stock info (WICS sector)
"""

import time
import logging
from typing import Any

import requests
import pandas as pd

logger = logging.getLogger("quantamental.api.krx")

BASE_URL = "https://data-dbg.krx.co.kr/svc/apis"


class KRXAPI:
    """Client for KRX Open API (data-dbg.krx.co.kr)."""

    def __init__(self, config: dict[str, Any]):
        api_cfg = config.get("api", {}).get("krx", {})
        self.api_key: str = api_cfg.get("api_key", "")
        self.retry_cfg: dict[str, Any] = config.get("retry", {})
        self._session = requests.Session()

    def _get(self, path: str, date: str) -> dict[str, Any]:
        """GET request with retry. Tries previous trading day if today returns empty."""
        from datetime import datetime, timedelta
        
        url = f"{BASE_URL}{path}"
        max_attempts = self.retry_cfg.get("max_attempts", 3)
        backoffs = self.retry_cfg.get("backoff_seconds", [10, 30, 90])
        delay_ms = self.retry_cfg.get("request_delay_ms", 100)

        # Try today first, fall back up to 3 days
        dates_to_try = [date]
        try:
            dt = datetime.strptime(date, "%Y%m%d")
            for i in range(1, 4):
                dates_to_try.append((dt - timedelta(days=i)).strftime("%Y%m%d"))
        except ValueError:
            pass

        for try_date in dates_to_try:
                try:
                    if delay_ms:
                        time.sleep(delay_ms / 1000)
                    resp = self._session.get(
                        url,
                        params={"basDd": try_date},
                        headers={"AUTH_KEY": self.api_key},
                        timeout=30,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("OutBlock_1"):
                            return data
                        # Empty data: try previous day
                        if try_date != dates_to_try[-1]:
                            continue
                        return data
                    # Any error: try previous day
                    if try_date != dates_to_try[-1]:
                        continue
                except Exception:
                    if try_date != dates_to_try[-1]:
                        continue
        raise RuntimeError(f"KRX failed for {path} (tried {len(dates_to_try)} dates)")

    # ── Daily Trading ────────────────────────────────────────

    def _parse_trading(self, data: dict) -> pd.DataFrame:
        """Parse OutBlock_1 into DataFrame with standard columns."""
        rows = data.get("OutBlock_1", [])
        parsed = []
        for r in rows:
            parsed.append({
                "code": str(r.get("ISU_CD", "")).zfill(6),
                "name": r.get("ISU_NM", ""),
                "date": r.get("BAS_DD", ""),
                "close": float(str(r.get("TDD_CLSPRC", "0")).replace(",","") or 0),
                "change": float(str(r.get("CMPPREVDD_PRC", "0")).replace(",","") or 0),
                "change_pct": float(str(r.get("FLUC_RT", "0")).replace(",","") or 0),
                "open": float(str(r.get("TDD_OPNPRC", "0")).replace(",","") or 0),
                "high": float(str(r.get("TDD_HGPRC", "0")).replace(",","") or 0),
                "low": float(str(r.get("TDD_LWPRC", "0")).replace(",","") or 0),
                "volume": int(float(r.get("ACC_TRDVOL", 0) or 0)),
                "amount": int(float(r.get("ACC_TRDVAL", 0) or 0)),
                "market_cap": int(float(r.get("MKTCAP", 0) or 0)),
                "shares": int(float(r.get("LIST_SHRS", 0) or 0)),
            })
        return pd.DataFrame(parsed)

    def get_kospi_daily(self, date: str) -> pd.DataFrame:
        """KOSPI daily trading — 945 stocks, includes close/volume/amount/market_cap."""
        data = self._get("/sto/stk_bydd_trd", date)
        df = self._parse_trading(data)
        df["market"] = "KOSPI"
        logger.info(f"KRX KOSPI daily: {len(df)} stocks")
        return df

    def get_kosdaq_daily(self, date: str) -> pd.DataFrame:
        """KOSDAQ daily trading — ~1820 stocks."""
        data = self._get("/sto/ksq_bydd_trd", date)
        df = self._parse_trading(data)
        df["market"] = "KOSDAQ"
        logger.info(f"KRX KOSDAQ daily: {len(df)} stocks")
        return df

    def get_supply(self, date: str = "") -> pd.DataFrame:
        """Combined KOSPI + KOSDAQ daily trading (supply/demand data)."""
        kospi = self.get_kospi_daily(date)
        kosdaq = self.get_kosdaq_daily(date)
        return pd.concat([kospi, kosdaq], ignore_index=True)

    # ── KRX Index (VKOSPI) ───────────────────────────────────

    def get_krx_index(self, date: str) -> pd.DataFrame:
        """KRX index series — 40 indices including VKOSPI."""
        data = self._get("/idx/krx_dd_trd", date)
        rows = data.get("OutBlock_1", [])
        parsed = []
        for r in rows:
            parsed.append({
                "date": r.get("BAS_DD", ""),
                "index_name": r.get("IDX_NM", ""),
                "index_class": r.get("IDX_CLSS", ""),
                "close": float(str(r.get("CLSPRC_IDX", "0")).replace(",","") or 0),
                "change": float(str(r.get("CMPPREVDD_IDX", "0")).replace(",","") or 0),
                "change_pct": float(str(r.get("FLUC_RT", "0")).replace(",","") or 0),
                "open": float(r.get("OPNPRC_IDX", 0) or 0),
                "high": float(r.get("HGPRC_IDX", 0) or 0),
                "low": float(r.get("LWPRC_IDX", 0) or 0),
                "volume": int(float(r.get("ACC_TRDVOL", 0) or 0)),
                "amount": int(float(r.get("ACC_TRDVAL", 0) or 0)),
                "market_cap": int(float(r.get("MKTCAP", 0) or 0)),
            })
        df = pd.DataFrame(parsed)
        logger.info(f"KRX index: {len(df)} indices")
        return df

    def get_vkospi(self, date: str) -> float:
        """Get VKOSPI value for the given date."""
        df = self.get_krx_index(date)
        vkospi_rows = df[df["index_name"].str.contains("변동성|VKOSPI|volatil", case=False, na=False)]
        if not vkospi_rows.empty:
            return float(vkospi_rows["close"].iloc[0])
        logger.warning("VKOSPI not found in KRX index data.")
        return 15.0  # fallback

    def get_market_indicators(self, date: str = "") -> pd.DataFrame:
        """Market indicators: VKOSPI + index data."""
        return self.get_krx_index(date)

    # ── Futures ──────────────────────────────────────────────

    def get_futures_daily(self, date: str) -> pd.DataFrame:
        """Futures daily trading — includes spot price for basis calculation."""
        data = self._get("/drv/fut_bydd_trd", date)
        rows = data.get("OutBlock_1", [])
        parsed = []
        for r in rows:
            parsed.append({
                "date": r.get("BAS_DD", ""),
                "code": str(r.get("ISU_CD", "")).zfill(6),
                "name": r.get("ISU_NM", ""),
                "product": r.get("PROD_NM", ""),
                "market_type": r.get("MKT_NM", ""),
                "close": float(str(r.get("TDD_CLSPRC", "0")).replace(",","") or 0),
                "spot_price": float(str(r.get("SPOT_PRC", "0")).replace(",","") or 0),
                "open": float(str(r.get("TDD_OPNPRC", "0")).replace(",","") or 0),
                "high": float(str(r.get("TDD_HGPRC", "0")).replace(",","") or 0),
                "low": float(str(r.get("TDD_LWPRC", "0")).replace(",","") or 0),
                "volume": int(float(r.get("ACC_TRDVOL", 0) or 0)),
                "amount": int(float(r.get("ACC_TRDVAL", 0) or 0)),
                "open_interest": int(float(r.get("ACC_OPNINT_QTY", 0) or 0)),
            })
        df = pd.DataFrame(parsed)
        logger.info(f"KRX futures: {len(df)} contracts")
        return df

    def get_futures_basis(self, date: str) -> float:
        """Compute futures basis = futures_price - spot_price for KOSPI200 nearest."""
        df = self.get_futures_daily(date)
        # Find KOSPI200 futures (most liquid, nearest month)
        k200 = df[df["name"].str.contains("KOSPI200|코스피200", case=False, na=False)]
        if not k200.empty:
            # Use the one with highest volume
            k200 = k200.sort_values("volume", ascending=False)
            futures_price = float(k200["close"].iloc[0])
            spot_price = float(k200["spot_price"].iloc[0])
            if spot_price > 0:
                basis = (futures_price / spot_price) - 1
                logger.info(f"Futures basis: {basis:.4f} ({basis*100:.2f}%)")
                return basis
        logger.warning("Could not compute futures basis.")
        return 0.0

    # ── ETF ──────────────────────────────────────────────────

    def get_etf_daily(self, date: str) -> pd.DataFrame:
        """ETF daily trading — 1144 ETFs."""
        data = self._get("/etp/etf_bydd_trd", date)
        rows = data.get("OutBlock_1", [])
        parsed = []
        for r in rows:
            parsed.append({
                "date": r.get("BAS_DD", ""),
                "code": str(r.get("ISU_CD", "")).zfill(6),
                "name": r.get("ISU_NM", ""),
                "close": float(str(r.get("TDD_CLSPRC", "0")).replace(",","") or 0),
                "change": float(str(r.get("CMPPREVDD_PRC", "0")).replace(",","") or 0),
                "change_pct": float(str(r.get("FLUC_RT", "0")).replace(",","") or 0),
                "open": float(str(r.get("TDD_OPNPRC", "0")).replace(",","") or 0),
                "high": float(str(r.get("TDD_HGPRC", "0")).replace(",","") or 0),
                "low": float(str(r.get("TDD_LWPRC", "0")).replace(",","") or 0),
                "volume": int(float(r.get("ACC_TRDVOL", 0) or 0)),
                "amount": int(float(r.get("ACC_TRDVAL", 0) or 0)),
                "market_cap": int(float(r.get("MKTCAP", 0) or 0)),
                "nav": float(r.get("NAV", 0) or 0),
            })
        df = pd.DataFrame(parsed)
        logger.info(f"KRX ETF: {len(df)} ETFs")
        return df

    def get_inverse_etf_return(self, date: str) -> float:
        """Get inverse ETF daily return (for sentiment signal)."""
        df = self.get_etf_daily(date)
        # Find inverse/인버스 ETFs
        inverse = df[df["name"].str.contains("인버스|INVERSE| inverse", case=False, na=False)]
        if not inverse.empty and len(inverse) >= 2:
            # Compute average return of inverse ETFs
            avg_return = inverse["change_pct"].mean() / 100
            logger.info(f"Inverse ETF avg return: {avg_return:.4f}")
            return avg_return
        logger.warning("No inverse ETFs found.")
        return 0.0

    # ── Sector Classification (WICS) ─────────────────────────

    def _parse_stock_info(self, data: dict) -> pd.DataFrame:
        """Parse stock base info response."""
        rows = data.get("OutBlock_1", [])
        parsed = []
        for r in rows:
            parsed.append({
                "code": str(r.get("ISU_CD", "")).zfill(6),
                "short_code": str(r.get("ISU_SRT_CD", "")).zfill(6),
                "name": r.get("ISU_NM", ""),
                "market": r.get("MKT_TP_NM", ""),
                "sector": r.get("SECT_TP_NM", ""),
                "list_date": r.get("LIST_DD", ""),
                "shares": int(float(r.get("LIST_SHRS", 0) or 0)),
                "par_value": r.get("PARVAL", ""),
            })
        return pd.DataFrame(parsed)

    def get_kospi_info(self, date: str) -> pd.DataFrame:
        """KOSPI stock base info with sector classification."""
        data = self._get("/sto/stk_isu_base_info", date)
        df = self._parse_stock_info(data)
        logger.info(f"KRX KOSPI info: {len(df)} stocks with sector data")
        return df

    def get_kosdaq_info(self, date: str) -> pd.DataFrame:
        """KOSDAQ stock base info with sector classification."""
        data = self._get("/sto/ksq_isu_base_info", date)
        df = self._parse_stock_info(data)
        logger.info(f"KRX KOSDAQ info: {len(df)} stocks with sector data")
        return df

    def get_sector_classification(self, date: str = "") -> pd.DataFrame:
        """Combined KOSPI + KOSDAQ sector classification (WICS)."""
        kospi = self.get_kospi_info(date)
        kosdaq = self.get_kosdaq_info(date)
        df = pd.concat([kospi, kosdaq], ignore_index=True)
        logger.info(f"KRX sector classification: {len(df)} stocks total")
        return df

    def get_short_interest(self, date: str = "") -> pd.DataFrame:
        """Short interest data — not available in current KRX API specs.
        Returns empty DataFrame as placeholder."""
        logger.warning("KRX short interest API not available in current specs.")
        return pd.DataFrame(columns=["code", "name", "short_balance", "short_ratio", "short_trend"])


def get_krx_client(config: dict[str, Any]) -> KRXAPI:
    """Factory for KRXAPI client."""
    return KRXAPI(config)
