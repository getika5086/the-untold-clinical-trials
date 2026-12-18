"""Small HTTP helper: JSON GET with polite pacing and retry with backoff.

Standard library only, so the pipeline runs anywhere Python 3.11+ does.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "untold-clinical-trials-pipeline/0.1 (research; static site build)"

_last_call = 0.0


def get_json(url: str, params: dict | None = None, *, min_interval: float = 1.3,
             retries: int = 6, timeout: float = 120.0) -> dict:
    """GET a URL and parse JSON.

    min_interval keeps us under ClinicalTrials.gov's informal limit of roughly
    50 requests a minute. Retries on network errors, 429 and 5xx, with
    exponential backoff; raises on anything else.
    """
    global _last_call
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    delay = 5.0
    for attempt in range(retries + 1):
        wait = min_interval - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            err = e
        if attempt == retries:
            raise RuntimeError(f"giving up on {url}: {err}") from err
        time.sleep(delay)
        delay = min(delay * 2, 120)
    raise AssertionError("unreachable")
