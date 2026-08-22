"""Parse a supplier's Telegram caption into structured listing fields.

Expected caption shape (order doesn't matter, labels are case-insensitive):

    Кроссовки Nike Air Max, 42 размер
    Цена: 4500
    Категория: Обувь
    Адрес: Москва, ул. Ленина 1
    Состояние: Новое

The first line with no recognised label becomes the title; any other
unlabelled lines are folded into the description instead of being
silently dropped (a common source of "where did the rest of the text
go?" complaints from suppliers).
"""
from __future__ import annotations

import re

_LABELS = {
    "цена": "price",
    "price": "price",
    "категория": "category",
    "category": "category",
    "адрес": "address",
    "address": "address",
    "состояние": "condition",
    "condition": "condition",
}

_PRICE_CLEAN_RE = re.compile(r"[^\d]")


def parse_caption(caption: str) -> dict:
    """Returns a dict with keys: title, description, price (int|None),
    category, address, condition — all present, empty string / None if
    not found. Never raises: unparseable input just yields more empty
    fields, which validation.py then flags for review.
    """
    fields = {
        "title": "",
        "description": "",
        "price": None,
        "category": "",
        "address": "",
        "condition": "",
    }
    description_lines: list[str] = []

    for raw_line in (caption or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        label, _, value = line.partition(":")
        key = _LABELS.get(label.strip().lower())
        value = value.strip()
        if key and value:
            if key == "price":
                digits = _PRICE_CLEAN_RE.sub("", value)
                fields["price"] = int(digits) if digits else None
            else:
                fields[key] = value
            continue

        if not fields["title"]:
            fields["title"] = line
        else:
            description_lines.append(line)

    fields["description"] = "\n".join(description_lines)
    return fields
