"""Build the Avito "автозагрузка" XML feed from validated listings.

Two rules that fix the most common breakage in hand-rolled feeds:

1. `<Id>` is the listing's own stable UUID, never a row number or a
   counter. If the Id of an ad changes between regenerations, Avito
   treats it as a brand new ad — the old one's views/stats/position are
   lost even though nothing about the product actually changed.
2. Only listings that already passed `validation.validate()` (empty
   error list) are included. A single bad row must not be able to make
   Avito reject the *entire* feed — Avito autoload does exactly that for
   a structurally invalid feed, so anything not obviously well-formed
   stays out rather than getting a "best guess" placeholder value.

IMPORTANT CAVEAT (put in the README too): Avito's exact required/optional
field set differs per category (electronics vs. real estate vs. jobs
have almost nothing in common). This module targets the generic
"Товары" (goods) category. Before going live, validate the generated
feed against Avito's own autoload validator and adjust field names for
your actual category — see https://autoload.avito.ru/format/ .
"""
from __future__ import annotations

from datetime import date, timedelta
from xml.sax.saxutils import escape

from .models import Listing, ListingStatus
from .validation import validate

DEFAULT_AD_LIFETIME_DAYS = 30


def build_feed(listings: list[Listing], *, today: date | None = None) -> str:
    today = today or date.today()
    date_begin = today.isoformat()
    date_end = (today + timedelta(days=DEFAULT_AD_LIFETIME_DAYS)).isoformat()

    ad_blocks = []
    for listing in listings:
        if listing.status == ListingStatus.ARCHIVED:
            continue
        if validate(listing):
            # Not ready — leave it out of the feed rather than publish a
            # half-formed ad. The bot/table already surfaces the reasons.
            continue
        ad_blocks.append(_build_ad(listing, date_begin, date_end))

    body = "\n".join(ad_blocks)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Ads formatVersion="3" target="Avito.ru">\n'
        f"{body}\n"
        "</Ads>\n"
    )


def _build_ad(listing: Listing, date_begin: str, date_end: str) -> str:
    images = "\n".join(
        f'      <Image url="{escape(url)}"/>' for url in listing.photo_urls
    )
    videos = "\n".join(
        f"      <VideoURL>{escape(url)}</VideoURL>" for url in listing.video_urls
    )

    return (
        "  <Ad>\n"
        f"    <Id>{escape(listing.listing_id)}</Id>\n"
        f"    <DateBegin>{date_begin}</DateBegin>\n"
        f"    <DateEnd>{date_end}</DateEnd>\n"
        "    <AdStatus>Free</AdStatus>\n"
        f"    <Address>{escape(listing.address)}</Address>\n"
        f"    <Category>{escape(listing.category)}</Category>\n"
        f"    <Condition>{escape(listing.condition)}</Condition>\n"
        f"    <Title>{escape(listing.title)}</Title>\n"
        f"    <Description><![CDATA[{listing.description}]]></Description>\n"
        f"    <Price>{listing.price}</Price>\n"
        "    <Images>\n"
        f"{images}\n"
        "    </Images>\n"
        + (f"    <Videos>\n{videos}\n    </Videos>\n" if videos else "")
        + "  </Ad>"
    )
