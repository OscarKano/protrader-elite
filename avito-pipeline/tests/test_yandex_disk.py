import pytest

from avito_pipeline.retry import PermanentError
from avito_pipeline.yandex_disk import YandexDiskClient, YandexDiskConfig


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data or {}
        self.text = text

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Records calls and returns scripted responses per (method, url-suffix)."""

    def __init__(self, script: dict):
        self.headers = {}
        self._script = script
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        for suffix, response_or_list in self._script.items():
            if url.endswith(suffix):
                if isinstance(response_or_list, list):
                    return response_or_list.pop(0)
                return response_or_list
        raise AssertionError(f"unscripted call: {method} {url}")


def _client(session, **overrides):
    config = YandexDiskConfig(oauth_token="test-token", **overrides)
    return YandexDiskClient(config, session=session)


def test_upload_and_publish_happy_path(tmp_path):
    local_file = tmp_path / "photo.jpg"
    local_file.write_bytes(b"fake-image-bytes")

    session = FakeSession(
        {
            "/resources": FakeResponse(201),  # mkdir
            "/resources/upload": FakeResponse(200, {"href": "https://upload.example/x", "method": "PUT"}),
            "https://upload.example/x": FakeResponse(201),
            "/resources/publish": FakeResponse(200),
        }
    )
    # separate the final metadata GET (also path "/resources") from mkdir:
    # use a list so the second hit to "/resources" returns public_url.
    session._script["/resources"] = [
        FakeResponse(201),
        FakeResponse(200, {"public_url": "https://disk.yandex.ru/i/abc123"}),
    ]

    client = _client(session)
    url = client.upload_and_publish(str(local_file), "abc123.jpg")

    assert url == "https://disk.yandex.ru/i/abc123"


def test_auth_failure_is_permanent_and_not_retried(tmp_path):
    local_file = tmp_path / "photo.jpg"
    local_file.write_bytes(b"x")

    session = FakeSession({"/resources": FakeResponse(401, text="invalid token")})
    client = _client(session)

    with pytest.raises(PermanentError):
        client.upload_and_publish(str(local_file), "abc123.jpg")

    # only one call: no retry loop burned on a bad token.
    assert len(session.calls) == 1


def test_missing_public_url_after_publish_is_permanent_error(tmp_path):
    local_file = tmp_path / "photo.jpg"
    local_file.write_bytes(b"x")

    session = FakeSession(
        {
            "/resources": [
                FakeResponse(201),
                FakeResponse(200, {}),  # no public_url in response
            ],
            "/resources/upload": FakeResponse(200, {"href": "https://upload.example/x", "method": "PUT"}),
            "https://upload.example/x": FakeResponse(201),
            "/resources/publish": FakeResponse(200),
        }
    )
    client = _client(session)

    with pytest.raises(PermanentError, match="no public_url"):
        client.upload_and_publish(str(local_file), "abc123.jpg")
