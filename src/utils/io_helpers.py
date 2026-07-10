"""I/O helpers for CSV, JSON, and XLSX artifacts with date suffixes."""

import json
from pathlib import Path
from typing import Any

import pandas as pd


def dated_path(base_dir: Path, prefix: str, date: str, ext: str) -> Path:
    """Build a date-suffixed file path: <base_dir>/<prefix>_<date>.<ext>"""
    return base_dir / f"{prefix}_{date}.{ext}"


def read_csv_safe(path: Path, **kwargs: Any) -> pd.DataFrame:
    """Read CSV with encoding fallback. Forces 'code' column to str."""
    if "dtype" not in kwargs:
        kwargs["dtype"] = {"code": str}
    try:
        return pd.read_csv(path, encoding="utf-8", **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp949", **kwargs)


def write_csv(df: pd.DataFrame, path: Path, **kwargs: Any) -> None:
    """Write DataFrame to CSV, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8", **kwargs)


def read_json(path: Path) -> dict[str, Any]:
    """Read JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(data: dict[str, Any], path: Path) -> None:
    """Write JSON file, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)


def read_excel(path: Path, **kwargs: Any) -> pd.DataFrame:
    """Read Excel file."""
    return pd.read_excel(path, **kwargs)


def write_excel(df: pd.DataFrame, path: Path, **kwargs: Any) -> None:
    """Write DataFrame to Excel, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(path, index=False, engine="openpyxl", **kwargs)


def glob_latest(base_dir: Path, prefix: str, ext: str) -> Path | None:
    """Find the most recent date-suffixed file matching <prefix>_*.<ext>"""
    pattern = f"{prefix}_*.{ext}"
    files = sorted(base_dir.glob(pattern), reverse=True)
    return files[0] if files else None
