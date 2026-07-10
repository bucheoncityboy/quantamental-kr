"""Toss Securities Open API client — verified against OpenAPI spec v1.2.2.

Endpoints:
- POST /oauth2/token                    → OAuth2 token (client_credentials)
- GET  /api/v1/accounts                  → Account list
- GET  /api/v1/holdings                  → Holdings (needs X-Tossinvest-Account: {seq})
- GET  /api/v1/prices?symbols=           → Current prices (multi-symbol, max 200)
- GET  /api/v1/candles?symbol=&interval= → Historical candles (1m or 1d)
- GET  /api/v1/stocks?symbols=           → Stock metadata
- GET  /api/v1/orderbook?symbol=         → Orderbook
"""

import time
import logging
import base64
from typing import Any

import requests
import pandas as pd

logger = logging.getLogger("quantamental.api.toss")


class TossAPI:
    """Client for Toss Securities Open API v1.2.2."""

    def __init__(self, config: dict[str, Any]):
        api_cfg = config.get("api", {}).get("toss", {})
        self.base_url: str = api_cfg.get(
            "base_url", "https://openapi.tossinvest.com"
        )
        self.key: str = api_cfg.get("key", "")
        self.secret: str = api_cfg.get("secret", "")
        self.retry_cfg: dict[str, Any] = config.get("retry", {})
        self._access_token: str | None = None
        self._account_no: str | None = None
        self._account_seq: str | None = None
        self._session = requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})

    # ── Auth ─────────────────────────────────────────────────

    def _get_token(self) -> str:
        if self._access_token:
            return self._access_token

        creds = base64.b64encode(
            f"{self.key}:{self.secret}".encode()
        ).decode()

        resp = requests.post(
            f"{self.base_url}/oauth2/token",
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"grant_type": "client_credentials"},
            timeout=15,
        )

        if resp.status_code != 200:
            body = resp.text[:300]
            if "IP address not allowed" in body:
                raise RuntimeError(f"Toss API: IP not whitelisted. {body}")
            raise RuntimeError(f"Toss OAuth2 failed ({resp.status_code}): {body}")

        data = resp.json()
        self._access_token = data.get("access_token", "")
        logger.info(f"Toss token obtained (expires in {data.get('expires_in', 0)}s)")
        return self._access_token

    # ── Account ──────────────────────────────────────────────

    def _get_account_seq(self) -> str:
        """Fetch accountSeq for X-Tossinvest-Account header (NOT accountNo!)."""
        if self._account_seq:
            return self._account_seq

        resp = self._request("GET", "/api/v1/accounts")
        data = resp.json()
        accounts = data.get("result", [])
        for acct in accounts:
            if acct.get("accountType") == "BROKERAGE":
                self._account_seq = str(acct["accountSeq"])
                self._account_no = acct.get("accountNo", "")
                logger.info(
                    f"Toss account: {self._account_no} (seq={self._account_seq})"
                )
                return self._account_seq

        raise RuntimeError("No BROKERAGE account found.")

    def _acct_headers(self) -> dict[str, str]:
        return {"X-Tossinvest-Account": self._get_account_seq()}

    # ── HTTP ─────────────────────────────────────────────────

    def _request(
        self, method: str, path: str, **kwargs: Any
    ) -> requests.Response:
        url = f"{self.base_url}{path}"
        max_attempts = self.retry_cfg.get("max_attempts", 3)
        backoffs = self.retry_cfg.get("backoff_seconds", [10, 30, 90])
        delay_ms = self.retry_cfg.get("request_delay_ms", 100)

        token = self._get_token()
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"
        kwargs["headers"] = headers

        for attempt in range(max_attempts):
            try:
                if delay_ms:
                    time.sleep(delay_ms / 1000)
                resp = self._session.request(method, url, **kwargs)

                if resp.status_code == 401 and attempt == 0:
                    logger.info("Token expired, refreshing...")
                    self._access_token = None
                    token = self._get_token()
                    headers["Authorization"] = f"Bearer {token}"
                    kwargs["headers"] = headers
                    continue

                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait = (
                        int(retry_after)
                        if retry_after
                        else backoffs[min(attempt, len(backoffs) - 1)]
                    )
                    logger.warning(f"Rate limited. Waiting {wait}s...")
                    time.sleep(wait)
                    continue

                # 404/400: no retry
                if resp.status_code in (400, 404):
                    logger.debug(f"Toss {resp.status_code}: {resp.text[:80]}")
                    resp.raise_for_status()

                resp.raise_for_status()
                return resp
            except requests.HTTPError:
                raise  # Don't retry HTTP errors
            except requests.RequestException as e:
                if attempt < max_attempts - 1:
                    wait = backoffs[min(attempt, len(backoffs) - 1)]
                    logger.warning(
                        f"Request failed (attempt {attempt + 1}/{max_attempts}): "
                        f"{e}. Retrying in {wait}s..."
                    )
                    time.sleep(wait)
                else:
                    raise

        raise RuntimeError(f"All {max_attempts} attempts failed for {method} {path}")

    # ── API Methods ──────────────────────────────────────────

    def get_accounts(self) -> list[dict[str, Any]]:
        """GET /api/v1/accounts"""
        resp = self._request("GET", "/api/v1/accounts")
        return resp.json().get("result", [])

    def get_balance(self) -> dict[str, Any]:
        """GET /api/v1/holdings — 보유 주식 + 현금.

        Returns: {holdings: [{code, name, qty, avg_price}], cash, total_value}
        """
        resp = self._request(
            "GET", "/api/v1/holdings",
            headers=self._acct_headers(),
        )
        data = resp.json()
        result = data.get("result", {})
        holdings = []
        stocks = result.get("stocks", [])
        for item in stocks:
            holdings.append({
                "code": str(item.get("symbol", "")),
                "name": item.get("name", ""),
                "qty": int(item.get("quantity", 0)),
                "avg_price": float(item.get("averagePrice", 0)),
            })
        summary = result.get("summary", {})
        return {
            "holdings": holdings,
            "cash": float(summary.get("cash", 0)),
            "total_value": float(summary.get("totalValue", 0)),
        }

    def get_prices(self, symbols: list[str]) -> pd.DataFrame:
        """GET /api/v1/prices?symbols= — 현재가 (max 200 symbols)."""
        all_rows = []
        # Batch by 200
        for i in range(0, len(symbols), 200):
            batch = symbols[i:i + 200]
            resp = self._request(
                "GET", "/api/v1/prices",
                params={"symbols": ",".join(batch)},
            )
            data = resp.json()
            for item in data.get("result", []):
                all_rows.append({
                    "code": item.get("symbol", ""),
                    "date": (item.get("timestamp", "") or "")[:10],
                    "last_price": float(item.get("lastPrice", 0)),
                    "currency": item.get("currency", "KRW"),
                })
        return pd.DataFrame(all_rows)

    def get_candles(
        self,
        symbol: str,
        interval: str = "1d",
        count: int = 60,
        adjusted: bool = True,
    ) -> pd.DataFrame:
        """GET /api/v1/candles — historical OHLCV candles.

        Args:
            symbol: Stock symbol (e.g. '005930').
            interval: '1m' for minute, '1d' for daily.
            count: Number of candles (max 200).
            adjusted: Whether to use adjusted prices.

        Returns:
            DataFrame with: date, open, high, low, close, volume
        """
        resp = self._request(
            "GET", "/api/v1/candles",
            params={
                "symbol": symbol,
                "interval": interval,
                "count": min(count, 200),
                "adjusted": str(adjusted).lower(),
            },
        )
        data = resp.json()
        candles = data.get("result", {}).get("candles", [])
        rows = []
        for c in candles:
            rows.append({
                "code": symbol,
                "date": (c.get("timestamp", "") or "")[:10],
                "open": float(c.get("openPrice", 0)),
                "high": float(c.get("highPrice", 0)),
                "low": float(c.get("lowPrice", 0)),
                "close": float(c.get("closePrice", 0)),
                "volume": int(c.get("volume", 0)),
            })
        return pd.DataFrame(rows)

    def get_adjusted_prices(
        self, codes: list[str], days: int = 60
    ) -> pd.DataFrame:
        """Fetch adjusted closing prices via /api/v1/candles for each stock."""
        all_rows = []
        for code in codes:
            try:
                candles = self.get_candles(str(code).zfill(6), interval="1d", count=days)
                for _, row in candles.iterrows():
                    all_rows.append({
                        "code": str(code).zfill(6),
                        "date": row["date"],
                        "adj_close": row["close"],
                    })
            except Exception as e:
                logger.warning(f"Failed candles for {code}: {e}")
                continue
        df = pd.DataFrame(all_rows)
        if not df.empty and "code" in df.columns:
            df["code"] = df["code"].astype(str).str.zfill(6)
        return df

    def get_sector_etf_prices(self, days: int = 60) -> pd.DataFrame:
        """Fetch sector ETF prices via candles.

        Uses representative sector ETF codes. Adjust based on actual listings.
        """
        sector_etfs = {
            "091170": "반도체", "091180": "바이오", "091190": "IT",
            "091200": "금융", "091210": "화학", "091220": "자동차",
            "091230": "에너지", "091240": "소비재", "091250": "철강",
            "091260": "건설",
        }
        all_rows = []
        for code, sector in sector_etfs.items():
            try:
                candles = self.get_candles(str(code).zfill(6), interval="1d", count=days)
                for _, row in candles.iterrows():
                    all_rows.append({
                        "code": str(code).zfill(6),
                        "sector": sector,
                        "date": row["date"],
                        "adj_close": row["close"],
                    })
            except Exception as e:
                logger.warning(f"Failed ETF candles for {code}: {e}")
                continue
        return pd.DataFrame(all_rows)

    def get_stock_info(self, symbols: list[str]) -> pd.DataFrame:
        """GET /api/v1/stocks?symbols= — stock metadata."""
        resp = self._request(
            "GET", "/api/v1/stocks",
            params={"symbols": ",".join(symbols)},
        )
        data = resp.json()
        rows = []
        for item in data.get("result", []):
            rows.append({
                "code": item.get("symbol", ""),
                "name": item.get("name", ""),
                "market": item.get("market", ""),
                "shares_outstanding": int(item.get("sharesOutstanding", 0)),
                "list_date": item.get("listDate", ""),
                "isin_code": item.get("isinCode", ""),
            })
        return pd.DataFrame(rows)

    def get_index_candles(self, symbol: str = "KOSPI", days: int = 80) -> pd.DataFrame:
        """Fetch KOSPI/KOSDAQ index candles from Market Indicators API.
        
        Args:
            symbol: 'KOSPI' or 'KOSDAQ'.
            days: Number of trading days.
        """
        try:
            resp = self._request(
                "GET", f"/api/v1/market-indicators/{symbol}/candles",
                params={"interval": "1d", "count": days},
            )
            data = resp.json()
            candles = data.get("result", {}).get("candles", [])
            rows = []
            for c in candles:
                rows.append({
                    "symbol": symbol,
                    "date": (c.get("timestamp", "") or "")[:10],
                    "close": float(c.get("closePrice", 0)),
                })
            return pd.DataFrame(rows)
        except Exception as e:
            logger.warning(f"Failed index candles for {symbol}: {e}")
            return pd.DataFrame()


    def get_investor_trading(self, symbol: str = "KOSPI", days: int = 20) -> pd.DataFrame:
        """Fetch market-level investor trading data.
        
        Returns foreign net buy per day for market sentiment / foreign flow proxy.
        """
        try:
            resp = self._request(
                "GET", f"/api/v1/market-indicators/{symbol}/investor-trading",
                params={"interval": "1d", "count": days},
            )
            data = resp.json()
            records = data.get("result", {}).get("records", [])
            rows = []
            for r in records:
                f = r.get("foreigner", {})
                buy = int(f.get("buyAmount", 0))
                sell = int(f.get("sellAmount", 0))
                rows.append({
                    "date": r.get("date", ""),
                    "foreign_net_buy": buy - sell,
                })
            return pd.DataFrame(rows)
        except Exception as e:
            logger.warning(f"Failed investor trading for {symbol}: {e}")
            return pd.DataFrame()

    def get_market_cap(self, codes: list[str]) -> pd.DataFrame:
        """Estimate market cap from stock info × current price."""
        info = self.get_stock_info(codes)
        if info.empty:
            return info

        # Get current prices
        try:
            prices = self.get_prices(codes)
            price_map = dict(zip(prices["code"], prices["last_price"]))
        except Exception:
            price_map = {}

        info["market_cap"] = info.apply(
            lambda r: r["shares_outstanding"] * price_map.get(r["code"], 0),
            axis=1,
        )
        info["name"] = info.get("name", info["code"])
        return info[["code", "name", "market_cap"]]


def get_toss_client(config: dict[str, Any]) -> TossAPI:
    """Factory for TossAPI client."""
    return TossAPI(config)
