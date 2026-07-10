"""Configuration loader — YAML + environment variables."""

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


def _find_project_root() -> Path:
    """Walk up from this file to find the project root (where config.yaml lives)."""
    current = Path(__file__).resolve().parent.parent.parent
    return current


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load config.yaml and overlay environment variables for secrets.

    Args:
        config_path: Optional explicit path to config.yaml.
                     Defaults to <project_root>/config.yaml.

    Returns:
        Merged configuration dict.
    """
    root = _find_project_root()

    # Load .env if present
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file)

    # Load YAML config
    if config_path is None:
        config_path = root / "config.yaml"
    else:
        config_path = Path(config_path)

    with open(config_path, "r", encoding="utf-8") as f:
        config: dict[str, Any] = yaml.safe_load(f)

    # Overlay API keys from environment
    config.setdefault("api", {})
    config["api"].setdefault("toss", {})
    config["api"].setdefault("krx", {})
    config["api"].setdefault("dart", {})

    if os.getenv("TOSS_API_KEY"):
        config["api"]["toss"]["key"] = os.getenv("TOSS_API_KEY")
    if os.getenv("TOSS_SECRET_KEY"):
        config["api"]["toss"]["secret"] = os.getenv("TOSS_SECRET_KEY")
    if os.getenv("KRX_API_KEY"):
        config["api"]["krx"]["api_key"] = os.getenv("KRX_API_KEY")
    if os.getenv("DART_API_KEY"):
        config["api"]["dart"]["api_key"] = os.getenv("DART_API_KEY")

    return config


def get_data_dir(config: dict[str, Any]) -> Path:
    """Return the resolved data directory path."""
    root = _find_project_root()
    return root / config.get("paths", {}).get("data_dir", "data")


def get_log_dir(config: dict[str, Any]) -> Path:
    """Return the resolved log directory path."""
    root = _find_project_root()
    return root / config.get("paths", {}).get("log_dir", "logs")
