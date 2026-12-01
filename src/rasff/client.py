"""Thin client for the public RASFF Window backend.

These are the same JSON endpoints the RASFF Window web app calls. They need no
login. Be polite: one worker, a small delay, retries with backoff.
"""
from __future__ import annotations

import time
from typing import Any, Iterator

import requests

BASE = "https://webgate.ec.europa.eu/rasff-window/backend/public"
SEARCH_URL = f"{BASE}/notification/search/consolidated/en/"
DETAIL_URL = f"{BASE}/notification/view/id/{{notif_id}}/en/"

# Every filter the web app sends. null = no filter.
EMPTY_FILTERS = {
    "notificationReference": None, "subject": None, "notifyingCountry": None,
    "originCountry": None, "distributionCountry": None, "notificationType": None,
    "notificationStatus": None, "notificationClassification": None,
    "notificationBasis": None, "productCategory": None, "actionTaken": None,
    "analyticalFinding": None, "nonAnalyticalFinding": None, "riskDecision": None,
}


class RasffClient:
    def __init__(self, delay_s: float = 0.25, max_retries: int = 5, timeout_s: int = 30):
        self.delay_s = delay_s
        self.max_retries = max_retries
        self.timeout_s = timeout_s
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "turned-away (open-data research; github.com/mintyfizz)",
        })

    def _request(self, method: str, url: str, **kw) -> Any:
        for attempt in range(1, self.max_retries + 1):
            try:
                r = self.session.request(method, url, timeout=self.timeout_s, **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"{r.status_code} from {url}")
                r.raise_for_status()
                time.sleep(self.delay_s)
                return r.json()
            except (requests.RequestException, ValueError):
                if attempt == self.max_retries:
                    raise
                time.sleep(min(60, 2 ** attempt))

    def search_page(self, page: int, per_page: int = 100) -> dict:
        body = {"parameters": {"pageNumber": page, "itemsPerPage": per_page}, **EMPTY_FILTERS}
        return self._request("POST", SEARCH_URL, json=body)

    def iter_summaries(self, per_page: int = 100, max_pages: int | None = None) -> Iterator[dict]:
        """Yield notification summaries, newest first."""
        first = self.search_page(1, per_page)
        total_pages = first["totalPages"]
        if max_pages:
            total_pages = min(total_pages, max_pages)
        yield from first["notifications"]
        for page in range(2, total_pages + 1):
            yield from self.search_page(page, per_page)["notifications"]

    def detail(self, notif_id: int) -> dict:
        return self._request("GET", DETAIL_URL.format(notif_id=notif_id))
