from avito_pipeline.caption_parser import parse_caption


def test_parses_labelled_fields_in_any_order():
    caption = (
        "Кроссовки Nike Air Max, 42 размер\n"
        "Цена: 4 500 руб\n"
        "Категория: Обувь\n"
        "Адрес: Москва, ул. Ленина 1\n"
        "Состояние: Новое\n"
    )
    fields = parse_caption(caption)
    assert fields["title"] == "Кроссовки Nike Air Max, 42 размер"
    assert fields["price"] == 4500
    assert fields["category"] == "Обувь"
    assert fields["address"] == "Москва, ул. Ленина 1"
    assert fields["condition"] == "Новое"


def test_extra_unlabelled_lines_go_to_description_not_lost():
    caption = "Куртка зимняя\nОчень тёплая, носили один сезон\nЦена: 3000"
    fields = parse_caption(caption)
    assert fields["title"] == "Куртка зимняя"
    assert fields["description"] == "Очень тёплая, носили один сезон"
    assert fields["price"] == 3000


def test_empty_caption_never_raises():
    fields = parse_caption("")
    assert fields["title"] == ""
    assert fields["price"] is None


def test_price_with_no_digits_is_none_not_a_crash():
    fields = parse_caption("Товар\nЦена: договорная")
    assert fields["price"] is None
