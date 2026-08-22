"""The "table" in the pipeline: one row per Listing.

Storage is behind a small Protocol so the same bot/feed-builder code runs
against a local CSV file (used in the offline demo and in tests, zero
credentials needed) or against a real Google Sheet in production. Google
Sheets was picked over a raw Yandex Disk .xlsx because gspread gives
row-level read/update without downloading and re-uploading the whole file
on every change — round-tripping a whole spreadsheet file for one edit is
a common source of the "editors clash and overwrite each other" bug in
DIY versions of this pipeline.
"""
from __future__ import annotations

import csv
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .models import Listing, ListingStatus, MediaAsset, MediaKind

_FIELDNAMES = [
    "listing_id",
    "source_message_id",
    "supplier_chat_id",
    "supplier_name",
    "title",
    "description",
    "price",
    "category",
    "address",
    "condition",
    "status",
    "validation_errors",
    "photo_urls",
    "video_urls",
    "created_at",
    "updated_at",
]


class ListingStore(Protocol):
    def upsert(self, listing: Listing) -> None: ...

    def get(self, listing_id: str) -> Listing | None: ...

    def all(self) -> list[Listing]: ...

    def find_by_message_id(self, chat_id: int, message_id: int) -> Listing | None: ...


def _row_from_listing(listing: Listing) -> dict:
    return {
        "listing_id": listing.listing_id,
        "source_message_id": listing.source_message_id,
        "supplier_chat_id": listing.supplier_chat_id,
        "supplier_name": listing.supplier_name,
        "title": listing.title,
        "description": listing.description,
        "price": listing.price if listing.price is not None else "",
        "category": listing.category,
        "address": listing.address,
        "condition": listing.condition,
        "status": listing.status.value,
        "validation_errors": json.dumps(listing.validation_errors, ensure_ascii=False),
        "photo_urls": json.dumps(listing.photo_urls, ensure_ascii=False),
        "video_urls": json.dumps(listing.video_urls, ensure_ascii=False),
        "created_at": listing.created_at.isoformat(),
        "updated_at": listing.updated_at.isoformat(),
    }


def _listing_from_row(row: dict) -> Listing:
    photo_urls = json.loads(row["photo_urls"] or "[]")
    video_urls = json.loads(row["video_urls"] or "[]")
    media = [
        MediaAsset(kind=MediaKind.PHOTO, telegram_file_id="", local_path="", public_url=u)
        for u in photo_urls
    ] + [
        MediaAsset(kind=MediaKind.VIDEO, telegram_file_id="", local_path="", public_url=u)
        for u in video_urls
    ]
    return Listing(
        listing_id=row["listing_id"],
        source_message_id=int(row["source_message_id"]),
        supplier_chat_id=int(row["supplier_chat_id"]),
        supplier_name=row["supplier_name"],
        title=row["title"],
        description=row["description"],
        price=int(row["price"]) if row["price"] not in ("", None) else None,
        category=row["category"],
        address=row["address"],
        condition=row["condition"],
        status=ListingStatus(row["status"]),
        validation_errors=json.loads(row["validation_errors"] or "[]"),
        media=media,
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


class LocalCsvStore:
    """CSV-backed store. Good for the offline demo, tests, and small setups
    that don't want a Google Sheets dependency at all."""

    def __init__(self, path: str | os.PathLike):
        self._path = Path(path)
        self._lock = threading.Lock()
        if not self._path.exists():
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=_FIELDNAMES).writeheader()

    def _read_all_rows(self) -> list[dict]:
        with self._path.open("r", newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def _write_all_rows(self, rows: list[dict]) -> None:
        tmp_path = self._path.with_suffix(".tmp")
        with tmp_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)
        tmp_path.replace(self._path)  # atomic on the same filesystem

    def upsert(self, listing: Listing) -> None:
        listing.updated_at = datetime.now(timezone.utc)
        with self._lock:
            rows = self._read_all_rows()
            new_row = _row_from_listing(listing)
            for i, row in enumerate(rows):
                if row["listing_id"] == listing.listing_id:
                    rows[i] = new_row
                    break
            else:
                rows.append(new_row)
            self._write_all_rows(rows)

    def get(self, listing_id: str) -> Listing | None:
        with self._lock:
            for row in self._read_all_rows():
                if row["listing_id"] == listing_id:
                    return _listing_from_row(row)
        return None

    def all(self) -> list[Listing]:
        with self._lock:
            return [_listing_from_row(r) for r in self._read_all_rows()]

    def find_by_message_id(self, chat_id: int, message_id: int) -> Listing | None:
        with self._lock:
            for row in self._read_all_rows():
                if (
                    int(row["source_message_id"]) == message_id
                    and int(row["supplier_chat_id"]) == chat_id
                ):
                    return _listing_from_row(row)
        return None


class GoogleSheetsStore:
    """Production store backed by a real Google Sheet via gspread.

    Requires the `gspread` package and a service-account credentials file
    (share the target sheet with the service account's email). Kept in
    the same module so bot/feed code only ever depends on `ListingStore`,
    never on gspread directly.
    """

    def __init__(self, spreadsheet_id: str, credentials_path: str, worksheet_name: str = "listings"):
        import gspread  # imported lazily: not a hard dependency for the demo/tests

        gc = gspread.service_account(filename=credentials_path)
        sh = gc.open_by_key(spreadsheet_id)
        try:
            self._ws = sh.worksheet(worksheet_name)
        except gspread.WorksheetNotFound:
            self._ws = sh.add_worksheet(worksheet_name, rows=1000, cols=len(_FIELDNAMES))
            self._ws.append_row(_FIELDNAMES)
        self._lock = threading.Lock()

    def _all_rows_with_index(self) -> list[tuple[int, dict]]:
        records = self._ws.get_all_records(expected_headers=_FIELDNAMES)
        # gspread row indices are 1-based and row 1 is the header.
        return [(i + 2, r) for i, r in enumerate(records)]

    def upsert(self, listing: Listing) -> None:
        listing.updated_at = datetime.now(timezone.utc)
        new_row = _row_from_listing(listing)
        values = [new_row[f] for f in _FIELDNAMES]
        with self._lock:
            for row_index, row in self._all_rows_with_index():
                if row["listing_id"] == listing.listing_id:
                    self._ws.update(f"A{row_index}", [values])
                    return
            self._ws.append_row(values)

    def get(self, listing_id: str) -> Listing | None:
        with self._lock:
            for _, row in self._all_rows_with_index():
                if row["listing_id"] == listing_id:
                    return _listing_from_row(row)
        return None

    def all(self) -> list[Listing]:
        with self._lock:
            return [_listing_from_row(r) for _, r in self._all_rows_with_index()]

    def find_by_message_id(self, chat_id: int, message_id: int) -> Listing | None:
        with self._lock:
            for _, row in self._all_rows_with_index():
                if (
                    int(row["source_message_id"]) == message_id
                    and int(row["supplier_chat_id"]) == chat_id
                ):
                    return _listing_from_row(row)
        return None
