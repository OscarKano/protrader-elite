"""Tiny HTTP server that hands Avito its autoload feed.

Avito polls a fixed URL on its own schedule (not faster than roughly once
an hour for most accounts). We regenerate the XML from the table on
demand but cache it for `cache_seconds` so a burst of requests — Avito
retrying after a timeout, a monitoring check, a manual refresh — doesn't
re-read the whole sheet and rebuild the XML for every hit.

Stdlib-only on purpose: this is the one piece of the pipeline that must
stay up unattended, so it has the smallest possible dependency surface.
"""
from __future__ import annotations

import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .avito_feed import build_feed
from .storage import ListingStore

logger = logging.getLogger(__name__)


class FeedCache:
    def __init__(self, store: ListingStore, cache_seconds: float = 300.0):
        self._store = store
        self._cache_seconds = cache_seconds
        self._lock = threading.Lock()
        self._cached_xml: str | None = None
        self._cached_at: float = 0.0

    def get_xml(self) -> str:
        with self._lock:
            now = time.monotonic()
            if self._cached_xml is not None and (now - self._cached_at) < self._cache_seconds:
                return self._cached_xml
            listings = self._store.all()
            xml = build_feed(listings)
            self._cached_xml = xml
            self._cached_at = now
            logger.info("regenerated Avito feed: %d listings total", len(listings))
            return xml


def make_handler(cache: FeedCache):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # route through logging, not stderr
            logger.info("%s - %s", self.address_string(), fmt % args)

        def do_GET(self):
            if self.path in ("/avito.xml", "/avito-feed.xml"):
                xml = cache.get_xml()
                body = xml.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/healthz":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"ok")
            else:
                self.send_response(404)
                self.end_headers()

    return Handler


def serve(store: ListingStore, host: str = "0.0.0.0", port: int = 8080, cache_seconds: float = 300.0):
    cache = FeedCache(store, cache_seconds=cache_seconds)
    server = ThreadingHTTPServer((host, port), make_handler(cache))
    logger.info("serving Avito feed on http://%s:%d/avito.xml", host, port)
    server.serve_forever()
