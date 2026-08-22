"""All runtime configuration in one place, read from environment variables
(optionally via a `.env` file — see `.env.example`). Nothing here has a
hardcoded secret; a missing required variable fails fast at startup
instead of the bot silently misbehaving later.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    pass


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"обязательная переменная окружения {name} не задана")
    return value


def _int_list(name: str) -> list[int]:
    raw = os.environ.get(name, "")
    return [int(x) for x in raw.split(",") if x.strip()]


@dataclass
class AppConfig:
    telegram_bot_token: str
    supplier_chat_ids: list[int]
    admin_chat_id: int | None

    yandex_disk_token: str
    yandex_disk_root: str

    sheet_backend: str  # "csv" or "google"
    csv_path: str
    google_sheet_id: str | None
    google_credentials_path: str | None

    feed_host: str
    feed_port: int
    feed_cache_seconds: float

    download_dir: str

    @classmethod
    def from_env(cls) -> "AppConfig":
        sheet_backend = os.environ.get("SHEET_BACKEND", "csv").lower()
        if sheet_backend not in ("csv", "google"):
            raise ConfigError("SHEET_BACKEND должен быть 'csv' или 'google'")

        google_sheet_id = os.environ.get("GOOGLE_SHEET_ID")
        google_credentials_path = os.environ.get("GOOGLE_CREDENTIALS_PATH")
        if sheet_backend == "google" and not (google_sheet_id and google_credentials_path):
            raise ConfigError(
                "SHEET_BACKEND=google требует GOOGLE_SHEET_ID и GOOGLE_CREDENTIALS_PATH"
            )

        admin_chat_id_raw = os.environ.get("ADMIN_CHAT_ID")

        return cls(
            telegram_bot_token=_require("TELEGRAM_BOT_TOKEN"),
            supplier_chat_ids=_int_list("SUPPLIER_CHAT_IDS"),
            admin_chat_id=int(admin_chat_id_raw) if admin_chat_id_raw else None,
            yandex_disk_token=_require("YANDEX_DISK_TOKEN"),
            yandex_disk_root=os.environ.get("YANDEX_DISK_ROOT", "/avito-pipeline"),
            sheet_backend=sheet_backend,
            csv_path=os.environ.get("CSV_PATH", "data/listings.csv"),
            google_sheet_id=google_sheet_id,
            google_credentials_path=google_credentials_path,
            feed_host=os.environ.get("FEED_HOST", "0.0.0.0"),
            feed_port=int(os.environ.get("FEED_PORT", "8080")),
            feed_cache_seconds=float(os.environ.get("FEED_CACHE_SECONDS", "300")),
            download_dir=os.environ.get("DOWNLOAD_DIR", "data/downloads"),
        )
