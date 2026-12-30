"""Настройки адаптера; относительные пути привязаны к каталогу .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

CONFIG_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    allowed_account_mode: str
    sqlite_path: Path


def load_config(config_dir: Path = CONFIG_DIR) -> Config:
    # Окружение процесса имеет приоритет; отсутствие .env допустимо.
    load_dotenv(config_dir / ".env")
    raw_path = (os.getenv("MT5_ADAPTER_SQLITE_PATH") or "data/mt5-adapter-operations.sqlite3").strip()
    if not raw_path or raw_path == ":memory:" or raw_path.lower().startswith("file:"):
        raise ValueError(f"MT5_ADAPTER_SQLITE_PATH must be a non-empty file path, got {raw_path!r}")

    sqlite_path = Path(raw_path)
    if not sqlite_path.is_absolute():
        sqlite_path = config_dir / sqlite_path

    return Config(
        host=os.getenv("MT5_ADAPTER_HOST", "127.0.0.1"),
        port=int(os.getenv("MT5_ADAPTER_PORT", "8080")),
        allowed_account_mode=os.getenv("MT5_ALLOWED_ACCOUNT_MODE", "demo").strip().lower(),
        sqlite_path=sqlite_path.resolve(),
    )
