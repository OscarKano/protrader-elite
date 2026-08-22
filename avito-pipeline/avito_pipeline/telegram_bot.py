"""Telegram side: turns supplier posts into rows in the table.

Design choices that address the usual failure modes of a hand-rolled bot:

* **Chat allowlist.** Only `SUPPLIER_CHAT_IDS` are ingested — anyone who
  can message the bot elsewhere cannot inject ads into the feed.
* **Album grouping.** Telegram delivers each photo of an album as a
  separate message sharing `media_group_id`; we buffer and merge them
  into one Listing instead of creating one ad per photo.
* **Idempotent by (chat_id, anchor message_id).** Re-processing the same
  post (bot restart, Telegram redelivery) updates the existing row
  instead of creating a duplicate ad.
* **Failures are visible.** Any exception while handling a post is caught
  per-post and reported to `ADMIN_CHAT_ID` instead of crashing the bot or
  vanishing into a log nobody reads.
"""
from __future__ import annotations

import asyncio
import logging
import traceback
import uuid
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message

from .caption_parser import parse_caption
from .config import AppConfig
from .models import Listing, ListingStatus, MediaAsset, MediaKind
from .storage import GoogleSheetsStore, ListingStore, LocalCsvStore
from .validation import validate
from .yandex_disk import YandexDiskClient, YandexDiskConfig

logger = logging.getLogger(__name__)

# How long to wait for more parts of an album before treating what we
# have as complete. Telegram sends album messages back-to-back within a
# fraction of a second in practice; 2s leaves comfortable margin.
ALBUM_FLUSH_SECONDS = 2.0


class AsyncMediaGroupBuffer:
    """asyncio-native version of dedup.MediaGroupBuffer.

    Kept separate from the sync one in dedup.py: blocking with
    `time.sleep` inside an aiogram handler would stall the whole bot's
    event loop, so this uses `asyncio.sleep` and per-group tasks instead.
    """

    def __init__(self, flush_after: float = ALBUM_FLUSH_SECONDS):
        self._flush_after = flush_after
        self._groups: dict[str, list[Message]] = {}
        self._lock = asyncio.Lock()

    async def add(self, media_group_id: str | None, message: Message) -> list[Message] | None:
        if media_group_id is None:
            return [message]

        async with self._lock:
            is_first = media_group_id not in self._groups
            self._groups.setdefault(media_group_id, []).append(message)

        if not is_first:
            return None  # an earlier `add` call owns flushing this group

        while True:
            before = len(self._groups.get(media_group_id, []))
            await asyncio.sleep(self._flush_after)
            async with self._lock:
                after = len(self._groups.get(media_group_id, []))
                if after == before:
                    return self._groups.pop(media_group_id, None)


class PipelineContext:
    def __init__(self, config: AppConfig):
        self.config = config
        self.yandex = YandexDiskClient(
            YandexDiskConfig(oauth_token=config.yandex_disk_token, root_folder=config.yandex_disk_root)
        )
        self.store: ListingStore
        if config.sheet_backend == "google":
            self.store = GoogleSheetsStore(config.google_sheet_id, config.google_credentials_path)
        else:
            self.store = LocalCsvStore(config.csv_path)
        self.album_buffer = AsyncMediaGroupBuffer()
        Path(config.download_dir).mkdir(parents=True, exist_ok=True)


def build_dispatcher(ctx: PipelineContext) -> Dispatcher:
    dp = Dispatcher()

    @dp.message(F.chat.id.in_(ctx.config.supplier_chat_ids), F.photo | F.video)
    async def on_supplier_media(message: Message, bot: Bot):
        group = await ctx.album_buffer.add(message.media_group_id, message)
        if group is None:
            return  # more parts of this album still coming

        try:
            await _process_group(ctx, bot, group)
        except Exception:
            logger.exception("failed to process message group from chat %s", message.chat.id)
            if ctx.config.admin_chat_id:
                await bot.send_message(
                    ctx.config.admin_chat_id,
                    "Ошибка обработки поста от поставщика "
                    f"(chat {message.chat.id}, message {message.message_id}):\n"
                    f"<pre>{traceback.format_exc()[-3000:]}</pre>",
                    parse_mode="HTML",
                )

    return dp


async def _process_group(ctx: PipelineContext, bot: Bot, group: list[Message]) -> None:
    anchor = min(group, key=lambda m: m.message_id)
    caption_source = next((m for m in group if m.caption), anchor)
    fields = parse_caption(caption_source.caption or "")

    existing = ctx.store.find_by_message_id(anchor.chat.id, anchor.message_id)
    listing = existing or Listing(
        listing_id=str(uuid.uuid4()),
        source_message_id=anchor.message_id,
        supplier_chat_id=anchor.chat.id,
        supplier_name=anchor.chat.full_name or str(anchor.chat.id),
    )
    listing.title = fields["title"] or listing.title
    listing.description = fields["description"] or listing.description
    listing.price = fields["price"] if fields["price"] is not None else listing.price
    listing.category = fields["category"] or listing.category
    listing.address = fields["address"] or listing.address
    listing.condition = fields["condition"] or listing.condition or "Новое"

    for message in group:
        asset = await _download_and_upload(ctx, bot, message)
        if asset:
            listing.media.append(asset)

    errors = validate(listing)
    listing.validation_errors = errors
    listing.status = ListingStatus.NEEDS_REVIEW if errors else ListingStatus.READY
    ctx.store.upsert(listing)

    if errors:
        await bot.send_message(
            anchor.chat.id,
            "Пост принят, но не попадёт в фид Авито, пока не исправлено:\n- "
            + "\n- ".join(errors),
            reply_to_message_id=anchor.message_id,
        )
    else:
        await bot.send_message(
            anchor.chat.id,
            "Принято, объявление готово к выгрузке на Авито.",
            reply_to_message_id=anchor.message_id,
        )


async def _download_and_upload(ctx: PipelineContext, bot: Bot, message: Message) -> MediaAsset | None:
    if message.photo:
        tg_file = message.photo[-1]  # largest resolution
        kind = MediaKind.PHOTO
    elif message.video:
        tg_file = message.video
        kind = MediaKind.VIDEO
    else:
        return None

    local_path = Path(ctx.config.download_dir) / tg_file.file_unique_id
    file_info = await bot.get_file(tg_file.file_id)
    await bot.download_file(file_info.file_path, destination=local_path)

    remote_name = f"{tg_file.file_unique_id}{Path(file_info.file_path).suffix}"
    public_url = await asyncio.to_thread(
        ctx.yandex.upload_and_publish, str(local_path), remote_name
    )

    return MediaAsset(
        kind=kind,
        telegram_file_id=tg_file.file_id,
        local_path=str(local_path),
        yandex_disk_path=f"{ctx.config.yandex_disk_root}/{remote_name}",
        public_url=public_url,
    )


async def run_with_context(ctx: PipelineContext) -> None:
    bot = Bot(token=ctx.config.telegram_bot_token)
    dp = build_dispatcher(ctx)
    await dp.start_polling(bot)


async def run() -> None:
    logging.basicConfig(level=logging.INFO)
    config = AppConfig.from_env()
    await run_with_context(PipelineContext(config))


if __name__ == "__main__":
    asyncio.run(run())
