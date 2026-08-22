from avito_pipeline.models import Listing, MediaAsset, MediaKind
from avito_pipeline.storage import LocalCsvStore


def _listing(listing_id="id-1", message_id=100, chat_id=1) -> Listing:
    return Listing(
        listing_id=listing_id,
        source_message_id=message_id,
        supplier_chat_id=chat_id,
        supplier_name="Поставщик",
        title="Товар",
        price=1500,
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


def test_upsert_then_get_roundtrips_fields(tmp_path):
    store = LocalCsvStore(tmp_path / "listings.csv")
    original = _listing()
    store.upsert(original)

    loaded = store.get("id-1")
    assert loaded is not None
    assert loaded.title == "Товар"
    assert loaded.price == 1500
    assert loaded.photo_urls == ["https://disk.yandex.ru/i/abc"]


def test_upsert_with_same_id_updates_in_place_not_duplicates(tmp_path):
    store = LocalCsvStore(tmp_path / "listings.csv")
    store.upsert(_listing())
    updated = _listing()
    updated.price = 2000
    store.upsert(updated)

    assert len(store.all()) == 1
    assert store.get("id-1").price == 2000


def test_find_by_message_id_locates_existing_row(tmp_path):
    store = LocalCsvStore(tmp_path / "listings.csv")
    store.upsert(_listing(message_id=555, chat_id=42))

    found = store.find_by_message_id(chat_id=42, message_id=555)
    assert found is not None
    assert found.listing_id == "id-1"

    assert store.find_by_message_id(chat_id=42, message_id=999) is None
