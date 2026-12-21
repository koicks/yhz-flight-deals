"""Tiny SerpApi client (standard library only).

The API key is read from the SERPAPI_KEY environment variable. It is never
written to disk or logged.
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://serpapi.com/search.json"


class SerpApiError(RuntimeError):
    pass


def get_api_key() -> str:
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if not key:
        raise SerpApiError(
            "SERPAPI_KEY is not set. Locally: export SERPAPI_KEY=... ; "
            "on GitHub: Settings > Secrets and variables > Actions > New repository secret."
        )
    return key


def search(params: dict, api_key: str, retries: int = 2, timeout: int = 90) -> dict:
    """Run one SerpApi search and return the parsed JSON."""
    query = {k: v for k, v in params.items() if v is not None and v != ""}
    query["api_key"] = api_key
    url = API_URL + "?" + urllib.parse.urlencode(query)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if "error" in data and not _is_empty_result(data["error"]):
                raise SerpApiError(data["error"])
            return data
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            last_err = SerpApiError(f"HTTP {e.code}: {body}")
            if e.code in (400, 401, 403):
                break  # bad request / bad key / out of credits: retrying won't help
        except (OSError, http.client.HTTPException, ValueError) as e:
            # Dropped connection, timeout or a cut-off/garbled reply. Must not escape as
            # another error type: that would end the scan and lose the searches already spent.
            last_err = e
        time.sleep(3 * (attempt + 1))
    raise SerpApiError(str(last_err).replace(api_key, "***"))  # messages end up in public files and logs


def _is_empty_result(msg: str) -> bool:
    # SerpApi reports "no results" as an error string; treat it as an empty result.
    return "hasn't returned any results" in msg or "no results" in msg.lower()


def account(api_key: str, timeout: int = 30) -> dict:
    """SerpApi account status. Free: does not count against the search quota."""
    url = "https://serpapi.com/account.json?" + urllib.parse.urlencode({"api_key": api_key})
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))
