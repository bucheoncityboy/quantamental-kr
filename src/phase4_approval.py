"""Phase 4: Manager Excel Approval — read O/X marks from candidate list."""

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from src.utils.config import get_data_dir
from src.utils.io_helpers import read_excel, write_csv

logger = logging.getLogger("quantamental.phase4")


def run_phase4(date: str, config: dict[str, Any]) -> pd.DataFrame:
    """Read manager O/X marks from candidate Excel and output approved universe.

    Args:
        date: Date string YYYYMMDD.
        config: Full configuration dict.

    Returns:
        DataFrame of approved stocks (승인 == 'O').
    """
    data_dir = get_data_dir(config)
    candidates_dir = data_dir / "candidates"
    final_dir = data_dir / "final"
    final_dir.mkdir(parents=True, exist_ok=True)

    # Read manager-edited candidate list (supports both old and new formats)
    candidate_path = candidates_dir / f"candidate_list_{date}.xlsx"
    rd = config.get("paths",{}).get("reports_dir","reports"); signal_path = Path(rd) / date / "Signal_Report.xlsx"

    if signal_path.exists():
        # New professional format — read "Signal Details" sheet
        candidates_df = pd.read_excel(signal_path, sheet_name="Signal Details", skiprows=3)
        logger.info("Reading from Signal_Report (professional format)")
    elif candidate_path.exists():
        # Old format
        candidates_df = read_excel(candidate_path)
        logger.info("Reading from candidate_list (legacy format)")
    else:
        raise FileNotFoundError(
            f"No candidate file found. Expected: {signal_path} or {candidate_path}"
        )

    # Find approval column (may be "승인" or "승인(O/X)")
    approval_col = None
    for col in candidates_df.columns:
        if "승인" in str(col):
            approval_col = col
            break
    if approval_col is None:
        raise ValueError(
            "Candidate list missing '승인' column. "
            "The file may have been corrupted. Please check the Excel."
        )

    # Filter approved (O or o, trim whitespace)
    approved = candidates_df[
        candidates_df[approval_col].astype(str).str.strip().str.upper() == "O"
    ].copy()

    if approved.empty:
        # No signals or none approved - this is valid, Phase 5 handles zero-candidate
        logger.info("No candidates approved (0 signals or no O marks). Phase 5 will handle zero-candidate.")
        approved = pd.DataFrame(columns=candidates_df.columns)

    logger.info(f"Manager approved {len(approved)}/{len(candidates_df)} candidates.")

    # Write final universe
    output_path = final_dir / f"final_universe_{date}.csv"
    write_csv(approved, output_path)
    logger.info(f"Final universe written to {output_path}")

    return approved
