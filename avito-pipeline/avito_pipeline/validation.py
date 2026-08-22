"""Validation gate between the table and the Avito feed.

This is the single most important module for "everything works
perfectly": it is the only thing standing between a supplier's typo and a
broken or rejected ad on Avito. A listing that fails any check here gets
status=NEEDS_REVIEW and is excluded from the feed builder — it never
reaches Avito half-formed.
"""
from __future__ import annotations

from .models import Listing

MIN_PRICE = 1
MAX_PRICE = 50_000_000
MAX_TITLE_LEN = 50  # Avito hard-limits ad titles to 50 characters.
MAX_DESCRIPTION_LEN = 7500
MIN_PHOTOS = 1
MAX_PHOTOS = 10  # Avito ignores/rejects extra images past its per-category cap.


def validate(listing: Listing) -> list[str]:
    """Return a list of human-readable problems; empty list = ready to publish."""
    errors: list[str] = []

    if not listing.title.strip():
        errors.append("нет названия")
    elif len(listing.title) > MAX_TITLE_LEN:
        errors.append(f"название длиннее {MAX_TITLE_LEN} символов")

    if listing.price is None:
        errors.append("не указана цена")
    elif not (MIN_PRICE <= listing.price <= MAX_PRICE):
        errors.append(f"цена вне диапазона {MIN_PRICE}-{MAX_PRICE}")

    if not listing.category.strip():
        errors.append("не указана категория")

    if not listing.address.strip():
        errors.append("не указан адрес")

    if len(listing.description) > MAX_DESCRIPTION_LEN:
        errors.append(f"описание длиннее {MAX_DESCRIPTION_LEN} символов")

    photo_count = len(listing.photo_urls)
    if photo_count < MIN_PHOTOS:
        errors.append("нет ни одной загруженной фотографии")
    elif photo_count > MAX_PHOTOS:
        errors.append(f"больше {MAX_PHOTOS} фото — Авито обрежет лишние")

    missing_uploads = [m for m in listing.media if not m.is_uploaded]
    if missing_uploads:
        errors.append(
            f"{len(missing_uploads)} файл(ов) ещё не загружены/не опубликованы на Яндекс.Диске"
        )

    return errors
