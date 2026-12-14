"""HTTP client kecil dengan timeout, redirect, dan retry (backoff eksponensial).

Memakai http.client karena GFW hanya menerima header 'x-api-key' huruf kecil.
URL tidak pernah ditulis ke log karena URL FIRMS memuat API key.
"""

import http.client
import logging
import time
import urllib.parse

log = logging.getLogger(__name__)


class FetchError(RuntimeError):
    """Request gagal dan tidak bisa dipulihkan dengan retry."""


def fetch(url, data=None, headers=None, tries=4, timeout=120, redirects=3):
    parts = urllib.parse.urlsplit(url)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    headers = {"User-Agent": "firewatch-nusantara", **(headers or {})}
    for attempt in range(1, tries + 1):
        conn = http.client.HTTPSConnection(parts.netloc, timeout=timeout)
        try:
            conn.request("POST" if data else "GET", path, body=data, headers=headers)
            resp = conn.getresponse()
            status, body = resp.status, resp.read()
            location = resp.getheader("Location")
        except (OSError, http.client.HTTPException) as err:
            reason = f"{type(err).__name__}: {err}"
        else:
            if status == 200:
                return body
            if status in (301, 302, 307, 308) and redirects:
                target = urllib.parse.urljoin(url, location)
                if urllib.parse.urlsplit(target).netloc != parts.netloc:
                    headers.pop("x-api-key", None)
                return fetch(target, data, headers, tries, timeout, redirects - 1)
            if status < 500 and status != 429:
                raise FetchError(f"HTTP {status}: {body.decode(errors='replace')[:200]}")
            reason = f"HTTP {status}"
        finally:
            conn.close()
        if attempt == tries:
            raise FetchError(f"Gagal setelah {tries} percobaan ({reason})")
        delay = 2**attempt
        log.warning("Percobaan %d/%d gagal (%s), ulangi dalam %ds",
                    attempt, tries, reason, delay)
        time.sleep(delay)
