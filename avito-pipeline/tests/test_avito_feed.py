from datetime import date

from avito_pipeline.avito_feed import build_feed
from avito_pipeline.models import Listing, ListingStatus, MediaAsset, MediaKind


def _ready_listing(listing_id: str) -> Listing:
    return Listing(
        listing_id=listing_id,
        source_message_id=1,
        supplier_chat_id=1,
        supplier_name="Поставщик",
        title="Товар <тест> & проверка",
        description="Описание с переносом\nстроки",
        price=1000,
        category="Разное",
        address="Москва",
        media=[
            MediaAsset(
                kind=MediaKind.PHOTO,
                telegram_file_id="f1",
                local_path="/tmp/f1.jpg",
                public_url="https://disk.yandex.ru/i/abc",
            )
        ],
    )


def test_valid_listing_appears_in_feed_with_stable_id():
    listing = _ready_listing("stable-uuid-1")
    xml = build_feed([listing], today=date(2026, 1, 1))
    assert "<Id>stable-uuid-1</Id>" in xml
    assert "https://disk.yandex.ru/i/abc" in xml
    assert "<DateBegin>2026-01-01</DateBegin>" in xml
    assert "<DateEnd>2026-01-31</DateEnd>" in xml


def test_invalid_listing_is_excluded_not_published_broken():
    broken = _ready_listing("broken-1")
    broken.price = None
    xml = build_feed([broken])
    assert "broken-1" not in xml


def test_archived_listing_is_excluded():
    archived = _ready_listing("archived-1")
    archived.status = ListingStatus.ARCHIVED
    xml = build_feed([archived])
    assert "archived-1" not in xml


def test_special_characters_are_escaped_not_left_raw():
    listing = _ready_listing("escape-1")
    xml = build_feed([listing])
    assert "<Title>Товар &lt;тест&gt; &amp; проверка</Title>" in xml


def test_feed_is_well_formed_xml():
    import xml.etree.ElementTree as ET

    listing = _ready_listing("wellformed-1")
    xml = build_feed([listing])
    root = ET.fromstring(xml)  # raises if malformed
    assert root.tag == "Ads"
