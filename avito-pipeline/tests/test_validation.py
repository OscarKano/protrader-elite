from avito_pipeline.models import Listing, MediaAsset, MediaKind
from avito_pipeline.validation import validate


def _base_listing(**overrides) -> Listing:
    listing = Listing(
        listing_id="id-1",
        source_message_id=1,
        supplier_chat_id=1,
        supplier_name="Поставщик",
        title="Товар",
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
    for key, value in overrides.items():
        setattr(listing, key, value)
    return listing


def test_well_formed_listing_passes():
    assert validate(_base_listing()) == []


def test_missing_price_is_flagged():
    errors = validate(_base_listing(price=None))
    assert any("цена" in e for e in errors)


def test_missing_photo_is_flagged():
    listing = _base_listing(media=[])
    errors = validate(listing)
    assert any("фотограф" in e for e in errors)


def test_unpublished_media_is_flagged():
    listing = _base_listing(
        media=[MediaAsset(kind=MediaKind.PHOTO, telegram_file_id="f1", local_path="/tmp/f1.jpg")]
    )
    errors = validate(listing)
    assert any("не загружены" in e for e in errors)


def test_title_too_long_is_flagged():
    listing = _base_listing(title="a" * 60)
    errors = validate(listing)
    assert any("название" in e for e in errors)
