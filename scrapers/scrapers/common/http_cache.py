import hashlib
import logging
from pathlib import Path
import time
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger("scrapers.http")


class CachedHttpClient:
    """Polite HTTP client with bounded retries, per-host throttling, and on-disk raw response caching."""

    def __init__(
        self,
        cache_dir: Path,
        user_agent: str,
        timeout_seconds: int = 15,
        delay_seconds: float = 0.25,
    ) -> None:
        self._cache_dir = cache_dir
        self._timeout = timeout_seconds
        self._delay = delay_seconds
        self._last_host_ts: dict[str, float] = {}
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.5",
            }
        )
        retry = Retry(
            total=3,
            backoff_factor=0.6,
            status_forcelist=(500, 502, 503, 504),
            allowed_methods=("GET", "HEAD"),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

    def _cache_path(self, namespace: str, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
        return self._cache_dir / "http" / namespace / f"{digest}.bin"

    def _throttle(self, url: str, delay_seconds: float | None = None) -> None:
        delay = self._delay if delay_seconds is None else delay_seconds
        if delay <= 0:
            return
        host = urlparse(url).netloc
        now = time.monotonic()
        prev = self._last_host_ts.get(host)
        if prev is not None:
            wait = delay - (now - prev)
            if wait > 0:
                time.sleep(wait)
        self._last_host_ts[host] = time.monotonic()

    def get_bytes(
        self,
        url: str,
        namespace: str,
        use_cache: bool = True,
        allow_404: bool = False,
        max_age_seconds: int | None = None,
        delay_seconds: float | None = None,
    ) -> tuple[bytes | None, bool]:
        """Fetch raw bytes from cache or network. Returns (content_or_None_on_404, from_cache)."""
        cache_file = self._cache_path(namespace, url)
        if use_cache and cache_file.is_file():
            is_fresh = True
            if max_age_seconds is not None:
                try:
                    age = time.time() - cache_file.stat().st_mtime
                    is_fresh = age <= max_age_seconds
                except OSError:
                    is_fresh = False
            if is_fresh:
                return cache_file.read_bytes(), True

        self._throttle(url, delay_seconds=delay_seconds)
        resp = self._session.get(url, timeout=self._timeout)
        if resp.status_code == 404 and allow_404:
            return None, False
        resp.raise_for_status()
        data = resp.content

        if use_cache:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_file = cache_file.with_suffix(".tmp")
            tmp_file.write_bytes(data)
            tmp_file.replace(cache_file)

        return data, False

    def get_text(
        self,
        url: str,
        namespace: str,
        encoding: str = "utf-8",
        use_cache: bool = True,
        allow_404: bool = False,
        max_age_seconds: int | None = None,
        delay_seconds: float | None = None,
    ) -> tuple[str | None, bool]:
        raw, from_cache = self.get_bytes(
            url,
            namespace=namespace,
            use_cache=use_cache,
            allow_404=allow_404,
            max_age_seconds=max_age_seconds,
            delay_seconds=delay_seconds,
        )
        if raw is None:
            return None, from_cache
        return raw.decode(encoding, errors="replace"), from_cache


def prune_cache(cache_dir: Path, max_age_days: int = 14) -> int:
    """Delete cached HTTP and parsed snapshot files older than max_age_days."""
    if not cache_dir.exists() or max_age_days <= 0:
        return 0
    cutoff = time.time() - (max_age_days * 86400)
    removed = 0
    for path in cache_dir.rglob("*"):
        if path.is_file():
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
    return removed
