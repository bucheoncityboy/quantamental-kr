"""Phase 0: Portfolio True-up — sync Toss balance to local state."""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from src.api.toss_api import get_toss_client
from src.utils.config import get_data_dir
from src.utils.io_helpers import read_json, write_json

logger = logging.getLogger("quantamental.phase0")


def run_phase0(date: str, config: dict[str, Any]) -> dict[str, Any]:
    """Force-sync portfolio state from Toss API.

    Args:
        date: Date string YYYYMMDD.
        config: Full configuration dict.

    Returns:
        Portfolio state dict with holdings, cash, total_value.
    """
    data_dir = get_data_dir(config)
    state_path = data_dir / "portfolio_state.json"

    # Read previous state for entry_date/signal_type preservation
    prev_state: dict[str, Any] = {}
    prev_holdings_map: dict[str, dict[str, Any]] = {}
    if state_path.exists():
        try:
            prev_state = read_json(state_path)
            for h in prev_state.get("holdings", []):
                prev_holdings_map[h["code"]] = h
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"Could not read previous portfolio state: {e}")

    # Fetch live balance
    client = get_toss_client(config)
    balance = client.get_balance()

    # Preserve entry_date and signal_type from previous state
    for holding in balance.get("holdings", []):
        code = holding.get("code")
        if not code:
            continue
        if code in prev_holdings_map:
            prev = prev_holdings_map[code]
            if "entry_date" in prev:
                holding["entry_date"] = prev["entry_date"]
            if "signal_type" in prev:
                holding["signal_type"] = prev["signal_type"]
        else:
            # New position — record entry date
            holding["entry_date"] = date

    # Add timestamp
    balance["synced_at"] = datetime.now().isoformat()
    balance["sync_date"] = date

    # Log diff
    prev_codes = set(prev_holdings_map.keys())
    new_codes = {h.get("code","") for h in balance.get("holdings", []) if h.get("code")}
    added = new_codes - prev_codes
    removed = prev_codes - new_codes
    if added:
        logger.info(f"New holdings: {added}")
    if removed:
        logger.info(f"Removed holdings: {removed}")

    # Write state
    write_json(balance, state_path)
    logger.info(
        f"Portfolio state synced: {len(balance.get('holdings', []))} holdings, "
        f"cash={balance.get('cash', 0):,.0f}, total={balance.get('total_value', 0):,.0f}"
    )

    return balance
