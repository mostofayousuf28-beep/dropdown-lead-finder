"""Web search without Google billing.

1. DuckDuckGo-style metasearch via the free `ddgs` library (no key).
2. Tavily (free 1,000 searches/month, no card) when ddgs fails or returns nothing.
   A per-run budget keeps Tavily inside the free plan.
"""
import logging
import os
import re
import time

import requests

log = logging.getLogger(__name__)

try:
    from ddgs import DDGS
except ImportError:  # pragma: no cover
    DDGS = None


class Search:
    def __init__(self, tavily_key=None, tavily_budget=None):
        self.tavily_key = tavily_key if tavily_key is not None else os.environ.get("TAVILY_API_KEY", "").strip()
        self.tavily_left = int(tavily_budget if tavily_budget is not None else os.environ.get("TAVILY_DAILY_BUDGET", 30))
        self.stats = {"ddgs": 0, "tavily": 0, "empty": 0}
        self._ddgs_fail = 0

    def query(self, q, n=8):
        """Return list of {title, url, snippet}."""
        res = []
        if DDGS is not None and self._ddgs_fail < 4:
            res = self._ddgs(q, n)
            if not res and '"' in q:  # exact-name search found nothing: try a looser one
                res = self._ddgs(q.replace('"', ""), n)
        if not res and self.tavily_key and self.tavily_left > 0:
            res = self._tavily(q, n)
        if not res:
            self.stats["empty"] += 1
        return res

    def _ddgs(self, q, n):
        for attempt in range(2):
            try:
                with DDGS(timeout=15) as d:
                    rows = list(d.text(q, max_results=n, backend="auto"))
                self.stats["ddgs"] += 1
                self._ddgs_fail = 0
                time.sleep(1.5)
                return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
                        for r in rows if r.get("href")]
            except Exception as e:  # noqa: BLE001
                if "no results" in str(e).lower():
                    self.stats["ddgs"] += 1
                    return []  # a real empty answer, not a blocked search
                log.info("ddgs error (%s)", str(e)[:80])
                time.sleep(4 * (attempt + 1))
        self._ddgs_fail += 1
        return []

    def _tavily(self, q, n):
        try:
            r = requests.post("https://api.tavily.com/search", timeout=30,
                              headers={"Authorization": f"Bearer {self.tavily_key}"},
                              json={"query": q, "max_results": min(n, 10), "search_depth": "basic"})
            r.raise_for_status()
            self.tavily_left -= 1
            self.stats["tavily"] += 1
            return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", "")}
                    for x in r.json().get("results", [])]
        except Exception as e:  # noqa: BLE001
            log.warning("Tavily failed: %s", str(e)[:100])
            return []


def fmt(results, limit=2500):
    """Search results as numbered text for the model."""
    out, size = [], 0
    for i, r in enumerate(results, 1):
        snippet = re.sub(r"\s+", " ", r["snippet"] or "")[:400]
        line = f"[{i}] {r['title']}\n{r['url']}\n{snippet}\n"
        size += len(line)
        if size > limit:
            break
        out.append(line)
    return "\n".join(out) or "(no results)"
