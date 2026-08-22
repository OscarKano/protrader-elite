"""Core data model shared by every stage of the pipeline.

Keeping one shared dataclass means the Telegram bot, the sheet storage and
the Avito feed builder can never disagree about what fields a listing has.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class MediaKind(str, Enum):
    PHOTO = "photo"
    VIDEO = "video"


class ListingStatus(str, Enum):
    """Lifecycle of a row between Telegram and Avito.

    NEEDS_REVIEW exists so a malformed supplier post degrades to "hidden
    from the feed" instead of "published broken" or "silently dropped".
    """

    NEEDS_REVIEW = "needs_review"
    READY = "ready"
    PUBLISHED = "published"
    ARCHIVED = "archived"


@dataclass
class MediaAsset:
    kind: MediaKind
    telegram_file_id: str
    local_path: str
    yandex_disk_path: str | None = None
    public_url: str | None = None

    @property
    def is_uploaded(self) -> bool:
        return self.public_url is not None


@dataclass
class Listing:
    """One row of the intermediate table / one future Avito ad."""

    listing_id: str
    """Stable UUID. Never derived from row position — Avito's <Id> must not
    change between feed regenerations or Avito treats it as a new ad and
    loses its stats/history."""

    source_message_id: int
    """Telegram message id the listing was built from. Used for dedup."""

    supplier_chat_id: int
    supplier_name: str

    title: str = ""
    description: str = ""
    price: int | None = None
    category: str = ""
    address: str = ""
    condition: str = "Новое"

    media: list[MediaAsset] = field(default_factory=list)
    status: ListingStatus = ListingStatus.NEEDS_REVIEW
    validation_errors: list[str] = field(default_factory=list)

    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def photo_urls(self) -> list[str]:
        return [m.public_url for m in self.media if m.kind == MediaKind.PHOTO and m.public_url]

    @property
    def video_urls(self) -> list[str]:
        return [m.public_url for m in self.media if m.kind == MediaKind.VIDEO and m.public_url]
