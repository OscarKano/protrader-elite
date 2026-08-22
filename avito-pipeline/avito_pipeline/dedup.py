"""Idempotency guard for the Telegram ingestion side.

An album (several photos in one post) arrives as *separate* Telegram
messages that share a `media_group_id`. Treating each one as its own
listing is a common bug — it turns one product post into N ads with one
photo each. `MediaGroupBuffer` waits briefly for all parts of a group
before handing them to the bot as a single Listing.

(Re-processing the same post after a restart is handled elsewhere: the
storage layer upserts by (chat_id, message_id) and Yandex Disk uploads
are keyed by the stable Telegram file_unique_id, so replaying a post
overwrites the same row/files instead of duplicating them.)
"""
from __future__ import annotations

import threading
import time


class MediaGroupBuffer:
    """Collects messages belonging to the same Telegram `media_group_id`
    and flushes them together once nothing new has arrived for `flush_after`
    seconds, or immediately for a message with no media_group_id at all.
    """

    def __init__(self, flush_after: float = 2.0):
        self._flush_after = flush_after
        self._groups: dict[str, list] = {}
        self._last_seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def add(self, media_group_id: str | None, message) -> list | None:
        """Returns the full list of buffered messages once the group is
        ready to flush, else None (still waiting for more parts)."""
        if media_group_id is None:
            return [message]

        with self._lock:
            self._groups.setdefault(media_group_id, []).append(message)
            self._last_seen[media_group_id] = time.monotonic()

        # Give Telegram a moment to deliver the rest of the album.
        time.sleep(self._flush_after)

        with self._lock:
            if time.monotonic() - self._last_seen[media_group_id] < self._flush_after:
                # Someone else's `add` call saw a newer message; let that
                # call be the one that flushes.
                return None
            messages = self._groups.pop(media_group_id, [])
            self._last_seen.pop(media_group_id, None)
            return messages or None
