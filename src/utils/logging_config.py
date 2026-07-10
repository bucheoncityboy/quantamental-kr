"""Structured logging setup for the pipeline."""

import logging
import sys
from datetime import datetime
from pathlib import Path


def setup_logging(log_dir: Path, date: str | None = None) -> logging.Logger:
    """Configure structured logging to both console and rotating file.

    Args:
        log_dir: Directory for log files.
        date: Optional date string (YYYYMMDD) for the log filename.
              Defaults to today.

    Returns:
        Root logger configured with handlers.
    """
    if date is None:
        date = datetime.now().strftime("%Y%m%d")

    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"pipeline_{date}.log"

    logger = logging.getLogger("quantamental")
    logger.setLevel(logging.DEBUG)

    # Avoid duplicate handlers on re-import
    if logger.handlers:
        return logger

    # File handler — full detail
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    logger.addHandler(fh)

    # Console handler — INFO and above
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%H:%M:%S",
    ))
    logger.addHandler(ch)

    return logger


def get_logger(name: str = "quantamental") -> logging.Logger:
    """Get a child logger."""
    return logging.getLogger(name)
