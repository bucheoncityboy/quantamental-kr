"""DART API client — financial statement data for blacklist filtering."""

import time
import logging
from typing import Any

import requests
import pandas as pd

logger = logging.getLogger("quantamental.api.dart")


class DARTAPI:
    """Client for DART (Data Analysis, Retrieval and Transfer) Open API."""

    def __init__(self, config: dict[str, Any]):
        api_cfg = config.get("api", {}).get("dart", {})
        self.base_url: str = api_cfg.get("base_url", "https://opendart.fss.or.kr")
        self.api_key: str = api_cfg.get("api_key", "")
        self.retry_cfg: dict[str, Any] = config.get("retry", {})
        self.retry_cfg["request_delay_ms"] = api_cfg.get("request_delay_ms",
            self.retry_cfg.get("request_delay_ms", 100))
        self._session = requests.Session()

    def _request(
        self, method: str, path: str, **kwargs: Any
    ) -> requests.Response:
        """Send request with retry logic."""
        url = f"{self.base_url}{path}"
        max_attempts = self.retry_cfg.get("max_attempts", 3)
        backoffs = self.retry_cfg.get("backoff_seconds", [10, 30, 90])
        delay_ms = self.retry_cfg.get("request_delay_ms", 100)

        # Always include API key
        params = kwargs.pop("params", {})
        params["crtfc_key"] = self.api_key
        kwargs["params"] = params

        for attempt in range(max_attempts):
            try:
                if delay_ms:
                    time.sleep(delay_ms / 1000)
                resp = self._session.request(method, url, **kwargs)
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait = int(retry_after) if retry_after else backoffs[min(attempt, len(backoffs) - 1)]
                    logger.warning(f"Rate limited. Waiting {wait}s...")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                if attempt < max_attempts - 1:
                    wait = backoffs[min(attempt, len(backoffs) - 1)]
                    logger.warning(
                        f"Request failed (attempt {attempt + 1}/{max_attempts}): {e}. "
                        f"Retrying in {wait}s..."
                    )
                    time.sleep(wait)
                else:
                    raise

        raise RuntimeError(f"All {max_attempts} attempts failed for {method} {path}")

    def get_financials(
        self, corp_code: str, bsns_year: str, reprt_code: str = "11011"
    ) -> dict[str, Any]:
        """Fetch financial statements for a single corporation.

        Args:
            corp_code: DART corporation code.
            bsns_year: Business year (e.g., "2025").
            reprt_code: Report code (11011 = annual, 11012 = semi-annual, 11013 = quarterly).

        Returns:
            Raw API response dict.
        """
        resp = self._request(
            "GET", "/api/fnlttSinglAcnt.json",
            params={
                "corp_code": corp_code,
                "bsns_year": bsns_year,
                "reprt_code": reprt_code,
            },
        )
        return resp.json()

    def get_corp_codes(self) -> pd.DataFrame:
        """Fetch the full corporation code list from DART.

        Returns:
            DataFrame with columns: corp_code, corp_name, stock_code, modify_date
        """
        resp = self._request("GET", "/api/corpCode.xml")
        # DART returns ZIP-compressed XML; handle accordingly
        import io
        import zipfile
        import xml.etree.ElementTree as ET

        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            xml_data = zf.read(zf.namelist()[0])

        root = ET.fromstring(xml_data)
        rows = []
        for item in root.findall("list"):
            stock_code = (item.findtext("stock_code") or "").strip()
            if stock_code:
                rows.append({
                    "corp_code": (item.findtext("corp_code") or "").strip(),
                    "corp_name": (item.findtext("corp_name") or "").strip(),
                    "stock_code": stock_code,
                    "modify_date": (item.findtext("modify_date") or "").strip(),
                })
        return pd.DataFrame(rows)

    def filter_blacklist(
        self, stock_codes: list[str], years: int = 3,
        checkpoint_path: str | None = None, checkpoint_interval: int = 50,
    ) -> pd.DataFrame:
        """Filter stocks with 3 consecutive years of operating loss or capital impairment.

        Args:
            stock_codes: List of stock codes to check.
            years: Number of years to look back.
            checkpoint_path: If set, save progress every N stocks (resilient to timeout).
            checkpoint_interval: Save checkpoint every N stocks.

        Returns:
            DataFrame of blacklisted stocks: code, name, reason
        """
        from datetime import datetime
        from pathlib import Path

        # Get corp code mapping
        corp_df = self.get_corp_codes()
        code_to_corp = dict(zip(corp_df["stock_code"], corp_df["corp_code"]))
        code_to_name = dict(zip(corp_df["stock_code"], corp_df["corp_name"]))

        current_year = datetime.now().year
        blacklist: list[dict] = []
        success_count = 0
        fail_count = 0
        processed = 0

        # Resume from checkpoint if exists
        if checkpoint_path:
            cp = Path(checkpoint_path)
            if cp.exists():
                try:
                    prev = pd.read_csv(cp)
                    done_codes = set(prev[prev["_done"] == 1]["code"].tolist())
                    bl_prev = prev[prev["_reason"].notna() & (prev["_reason"] != "")]
                    blacklist = bl_prev[["code", "name", "reason"]].to_dict("records")
                    processed = len(done_codes)
                    success_count = processed
                    stock_codes = [c for c in stock_codes if c not in done_codes]
                    logger.info(f"DART checkpoint resume: {processed} done, "
                                f"{len(blacklist)} flagged, {len(stock_codes)} remaining")
                except Exception as e:
                    logger.warning(f"DART checkpoint load failed: {e}, starting fresh.")

        for stock_code in stock_codes:
            corp_code = code_to_corp.get(stock_code)
            if not corp_code:
                processed += 1
                continue

            operating_losses = 0
            capital_impaired = False
            stock_failed = False

            for y in range(current_year - years, current_year):
                try:
                    data = self.get_financials(corp_code, str(y))
                    for item in data.get("list", []):
                        account_nm = item.get("account_nm", "")
                        thstrm_amount = item.get("thstrm_amount", "0")
                        try:
                            amount = int(str(thstrm_amount).replace(",", ""))
                        except (ValueError, TypeError):
                            amount = 0

                        if "영업이익" in account_nm or "영업손실" in account_nm:
                            if amount < 0:
                                operating_losses += 1
                        if "자본잠식" in account_nm or ("자본" in account_nm and "잠식" in account_nm):
                            capital_impaired = True
                except Exception as e:
                    logger.warning(f"DART financials failed for {stock_code} ({y}): {e}")
                    stock_failed = True
                    continue

            if stock_failed:
                fail_count += 1
            else:
                success_count += 1

            if operating_losses >= years or capital_impaired:
                reason_parts = []
                if operating_losses >= years:
                    reason_parts.append(f"{years}년 연속 영업적자")
                if capital_impaired:
                    reason_parts.append("자본잠식")
                blacklist.append({
                    "code": stock_code,
                    "name": code_to_name.get(stock_code, stock_code),
                    "reason": ", ".join(reason_parts),
                })

            processed += 1

            # Checkpoint every N stocks
            if checkpoint_path and processed % checkpoint_interval == 0:
                self._save_checkpoint(
                    checkpoint_path, blacklist, processed, success_count, fail_count
                )
                elapsed_pct = processed / (processed + len(stock_codes) - 
                    sum(1 for c in stock_codes if c == stock_code)) * 100 if stock_codes else 100
                logger.info(f"DART progress: {processed}/{processed + len(stock_codes) - 1} "
                            f"({success_count} ok, {fail_count} fail, {len(blacklist)} flagged)")

        # Final save
        if checkpoint_path:
            self._save_checkpoint(
                checkpoint_path, blacklist, processed, success_count, fail_count, final=True
            )

        logger.info(f"DART blacklist: {success_count}/{processed} stocks checked, "
                     f"{fail_count} failed, {len(blacklist)} flagged")
        result = pd.DataFrame(blacklist) if blacklist else pd.DataFrame(columns=["code", "name", "reason"])
        return result

    def _save_checkpoint(
        self, path: str, blacklist: list[dict],
        processed: int, success: int, fail: int, final: bool = False,
    ) -> None:
        """Save DART progress checkpoint so a timeout/restart can resume."""
        bl_df = pd.DataFrame(blacklist) if blacklist else pd.DataFrame(columns=["code", "name", "reason"])
        if not bl_df.empty and "code" in bl_df.columns:
            bl_df["code"] = bl_df["code"].astype(str).str.zfill(6)
        bl_df["_done"] = 1
        bl_df["_reason"] = bl_df["reason"]
        bl_df.to_csv(path, index=False)
        if final:
            # On final, strip internal columns
            final_df = bl_df[["code", "name", "reason"]]
            final_df.to_csv(path, index=False)



def get_dart_client(config: dict[str, Any]) -> DARTAPI:
    """Factory for DARTAPI client."""
    return DARTAPI(config)
