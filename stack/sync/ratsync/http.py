"""Gedrosselter HTTP-Client: seriell, Mindestabstand, Backoff bei 429/5xx."""
from __future__ import annotations

import logging
import time
from typing import Callable

import httpx

log = logging.getLogger(__name__)

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class FetchError(Exception):
    def __init__(self, url: str, message: str, status: int | None = None):
        super().__init__(f"{message} ({url})")
        self.url = url
        self.status = status


class ThrottledClient:
    def __init__(self, user_agent: str, min_interval: float, timeout: float, max_retries: int,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._last = 0.0
        self.requests = 0
        self.delayed = False  # True, sobald einmal 429/5xx aufgetreten ist
        self.client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=timeout, follow_redirects=True, transport=transport)

    def close(self) -> None:
        self.client.close()

    def _wait_turn(self) -> None:
        delta = self._clock() - self._last
        if delta < self.min_interval:
            self._sleep(self.min_interval - delta)
        self._last = self._clock()

    def _request(self, url: str, stream: bool = False) -> httpx.Response:
        backoff = 30.0
        for attempt in range(self.max_retries + 1):
            self._wait_turn()
            self.requests += 1
            try:
                if stream:
                    req = self.client.build_request("GET", url, headers={"Accept": "*/*"})
                    resp = self.client.send(req, stream=True)
                else:
                    resp = self.client.get(url)
            except httpx.TransportError as exc:
                if attempt == self.max_retries:
                    raise FetchError(url, f"Netzwerkfehler: {exc}") from exc
                log.warning("Netzwerkfehler bei %s: %s, warte %.0f s", url, exc, backoff)
                self.delayed = True
                self._sleep(backoff)
                backoff = min(backoff * 2, 900)
                continue
            if resp.status_code in RETRY_STATUS and attempt < self.max_retries:
                if stream:
                    resp.close()
                wait = backoff
                ra = resp.headers.get("Retry-After")
                if ra and ra.isdigit():
                    wait = max(wait, float(ra))
                log.warning("HTTP %s bei %s, warte %.0f s", resp.status_code, url, wait)
                self.delayed = True
                self._sleep(wait)
                backoff = min(backoff * 2, 900)
                continue
            if resp.status_code >= 400:
                if stream:
                    resp.close()
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            return resp
        raise FetchError(url, "zu viele Wiederholungen")  # pragma: no cover

    def get_json(self, url: str) -> dict:
        resp = self._request(url)
        ctype = resp.headers.get("content-type", "")
        if "json" not in ctype:
            # z. B. die Browser-Prüfung der WAF liefert HTML
            raise FetchError(url, f"keine JSON-Antwort ({ctype or 'ohne Content-Type'})", resp.status_code)
        try:
            return resp.json()
        except ValueError as exc:
            raise FetchError(url, "ungültiges JSON") from exc

    def download(self, url: str, path: str, max_bytes: int) -> int:
        """Lädt eine Datei nach `path`. Gibt die Größe zurück."""
        resp = self._request(url, stream=True)
        size = 0
        try:
            with open(path, "wb") as fh:
                for chunk in resp.iter_bytes(1 << 16):
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError(url, f"Datei größer als {max_bytes // (1 << 20)} MB")
                    fh.write(chunk)
        finally:
            resp.close()
        return size
