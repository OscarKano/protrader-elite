"""Yandex.Disk client: upload a local file and get back a public URL.

The two most common ways this breaks in hand-rolled versions:

1. Uploading the file but never calling `publish`, so the sheet/feed ends
   up with a private link that Avito (or a browser) can't open.
2. Re-uploading the same file on every retry because the upload path
   collides, leaving orphaned duplicates. We upload to a path keyed by the
   Telegram file_id, which is stable, so a retried upload overwrites
   itself instead of duplicating.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from .retry import PermanentError, retry

logger = logging.getLogger(__name__)

API_BASE = "https://cloud-api.yandex.net/v1/disk"

# Errors worth retrying: network hiccups and Yandex's own 5xx/429s.
_RETRYABLE = (requests.ConnectionError, requests.Timeout)


@dataclass
class YandexDiskConfig:
    oauth_token: str
    root_folder: str = "/avito-pipeline"
    request_timeout: float = 30.0


class YandexDiskClient:
    def __init__(self, config: YandexDiskConfig, session: requests.Session | None = None):
        self._config = config
        self._session = session or requests.Session()
        self._session.headers["Authorization"] = f"OAuth {config.oauth_token}"
        self._ensured_dirs: set[str] = set()

    # -- public API ---------------------------------------------------

    def upload_and_publish(self, local_path: str, remote_name: str) -> str:
        """Upload `local_path`, publish it, and return a public URL.

        `remote_name` should be a stable key (we use the Telegram file_id)
        so retries overwrite rather than duplicate.
        """
        remote_path = f"{self._config.root_folder}/{remote_name}"
        self._ensure_parent_dir(remote_path)
        self._upload(local_path, remote_path)
        self._publish(remote_path)
        return self._get_public_url(remote_path)

    # -- internals ------------------------------------------------------

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        def call() -> requests.Response:
            resp = self._session.request(
                method, url, timeout=self._config.request_timeout, **kwargs
            )
            if resp.status_code in (401, 403):
                raise PermanentError(
                    f"Yandex Disk auth rejected ({resp.status_code}): {resp.text[:300]}"
                )
            if resp.status_code == 404:
                raise PermanentError(f"Yandex Disk 404 for {url}: {resp.text[:300]}")
            if resp.status_code >= 500 or resp.status_code == 429:
                resp.raise_for_status()  # -> requests.HTTPError, retried below
            return resp

        return retry(call, retry_on=_RETRYABLE + (requests.HTTPError,))

    def _ensure_parent_dir(self, remote_path: str) -> None:
        folder = remote_path.rsplit("/", 1)[0]
        if folder in self._ensured_dirs or folder in ("", "/"):
            self._ensured_dirs.add(folder)
            return
        resp = self._request(
            "PUT", f"{API_BASE}/resources", params={"path": folder}
        )
        # 409 = already exists, which is fine.
        if resp.status_code not in (201, 409):
            raise PermanentError(
                f"could not create Yandex Disk folder {folder}: "
                f"{resp.status_code} {resp.text[:300]}"
            )
        self._ensured_dirs.add(folder)

    def _upload(self, local_path: str, remote_path: str) -> None:
        resp = self._request(
            "GET",
            f"{API_BASE}/resources/upload",
            params={"path": remote_path, "overwrite": "true"},
        )
        upload_href = resp.json()["href"]
        upload_method = resp.json().get("method", "PUT")

        def do_upload() -> requests.Response:
            with open(local_path, "rb") as fh:
                r = self._session.request(
                    upload_method, upload_href, data=fh,
                    timeout=self._config.request_timeout,
                )
            if r.status_code >= 500:
                r.raise_for_status()
            return r

        upload_resp = retry(do_upload, retry_on=_RETRYABLE + (requests.HTTPError,))
        if upload_resp.status_code not in (201, 202):
            raise PermanentError(
                f"upload of {local_path} failed: "
                f"{upload_resp.status_code} {upload_resp.text[:300]}"
            )

    def _publish(self, remote_path: str) -> None:
        self._request(
            "PUT", f"{API_BASE}/resources/publish", params={"path": remote_path}
        )

    def _get_public_url(self, remote_path: str) -> str:
        resp = self._request(
            "GET", f"{API_BASE}/resources",
            params={"path": remote_path, "fields": "public_url"},
        )
        public_url = resp.json().get("public_url")
        if not public_url:
            raise PermanentError(
                f"{remote_path} has no public_url after publish "
                "(publish may have silently failed)"
            )
        return public_url
