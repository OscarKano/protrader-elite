#!/usr/bin/env python3
"""End-to-end offline demo of the pipeline: fake Telegram posts -> table ->
Avito XML feed. No network calls, no tokens needed — this exercises the
exact same code (models, caption_parser, validation, storage, avito_feed)
that the real bot uses; only Telegram and Yandex Disk are stubbed out.

Run: python demo.py
"""
from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from avito_pipeline.avito_feed import build_feed
from avito_pipeline.caption_parser import parse_caption
from avito_pipeline.models import Listing, ListingStatus, MediaAsset, MediaKind
from avito_pipeline.storage import LocalCsvStore
from avito_pipeline.validation import validate


class FakeYandexDisk:
    """Stands in for YandexDiskClient: same shape, no real HTTP call."""

    def upload_and_publish(self, local_path: str, remote_name: str) -> str:
        return f"https://disk.yandex.ru/i/fake-{remote_name}"


# --- Simulated incoming supplier posts (this is what the Telegram bot
# would receive as `message.caption` + downloaded media files) ---------

FAKE_POSTS = [
    {
        "supplier": "Поставщик Оптторг",
        "caption": (
            "Кроссовки Nike Air Max, 42 размер\n"
            "Почти новые, носили пару раз\n"
            "Цена: 4500\n"
            "Категория: Обувь\n"
            "Адрес: Москва, ул. Ленина 1\n"
            "Состояние: Б/у"
        ),
        "photos": 3,
    },
    {
        "supplier": "Поставщик Оптторг",
        "caption": (
            "Куртка зимняя мужская\n"
            "Категория: Одежда\n"
            "Адрес: Москва, ул. Ленина 1"
            # no price on purpose: this post should fail validation
        ),
        "photos": 2,
    },
    {
        "supplier": "ИП Смирнова",
        "caption": (
            "Стол письменный ИКЕА\n"
            "Цена: 3200\n"
            "Категория: Мебель\n"
            "Адрес: Санкт-Петербург, Невский пр-т 10\n"
            "Состояние: Б/у"
        ),
        "photos": 1,
    },
]


def main() -> None:
    workdir = Path(tempfile.mkdtemp(prefix="avito_pipeline_demo_"))
    csv_path = workdir / "listings.csv"
    store = LocalCsvStore(csv_path)
    yandex = FakeYandexDisk()

    print(f"Рабочая директория демо: {workdir}\n")

    for i, post in enumerate(FAKE_POSTS, start=1):
        fields = parse_caption(post["caption"])
        listing = Listing(
            listing_id=str(uuid.uuid4()),
            source_message_id=1000 + i,
            supplier_chat_id=1,
            supplier_name=post["supplier"],
            title=fields["title"],
            description=fields["description"],
            price=fields["price"],
            category=fields["category"],
            address=fields["address"],
            condition=fields["condition"] or "Новое",
        )

        for photo_idx in range(post["photos"]):
            file_id = f"post{i}-photo{photo_idx}"
            public_url = yandex.upload_and_publish(f"/tmp/{file_id}.jpg", f"{file_id}.jpg")
            listing.media.append(
                MediaAsset(
                    kind=MediaKind.PHOTO,
                    telegram_file_id=file_id,
                    local_path=f"/tmp/{file_id}.jpg",
                    public_url=public_url,
                )
            )

        errors = validate(listing)
        listing.validation_errors = errors
        listing.status = ListingStatus.NEEDS_REVIEW if errors else ListingStatus.READY
        store.upsert(listing)

        status_line = "ГОТОВО К ВЫГРУЗКЕ" if not errors else f"ТРЕБУЕТ ПРАВКИ: {'; '.join(errors)}"
        print(f"[Пост {i}] {post['supplier']}: {listing.title!r} -> {status_line}")

    print(f"\nВсего строк в таблице: {len(store.all())}")
    print(f"Таблица (CSV) сохранена в: {csv_path}\n")

    feed_xml = build_feed(store.all())
    ready_count = feed_xml.count("<Ad>")
    print(f"Сгенерированный фид Авито содержит {ready_count} объявлений "
          f"(из {len(store.all())} строк — остальные исключены до исправления):\n")
    print(feed_xml)

    feed_path = workdir / "avito.xml"
    feed_path.write_text(feed_xml, encoding="utf-8")
    print(f"Фид также сохранён в: {feed_path}")


if __name__ == "__main__":
    main()
