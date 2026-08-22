#!/usr/bin/env python3
"""Production entrypoint: runs the Telegram bot and the Avito feed HTTP
server side by side in one process.

Usage: cp .env.example .env, fill it in, then `python main.py`.
"""
from __future__ import annotations

import asyncio
import logging
import threading

from dotenv import load_dotenv

from avito_pipeline import telegram_bot
from avito_pipeline.config import AppConfig
from avito_pipeline.feed_server import serve
from avito_pipeline.telegram_bot import PipelineContext


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    config = AppConfig.from_env()
    ctx = PipelineContext(config)

    feed_thread = threading.Thread(
        target=serve,
        kwargs=dict(store=ctx.store, host=config.feed_host, port=config.feed_port,
                    cache_seconds=config.feed_cache_seconds),
        daemon=True,
    )
    feed_thread.start()

    asyncio.run(telegram_bot.run_with_context(ctx))


if __name__ == "__main__":
    main()
