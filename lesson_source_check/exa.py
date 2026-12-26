"""Exa search client, fixture-backed mock client and domain helpers."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

TWO_PART_SUFFIXES = {
    "co.uk", "ac.uk", "gov.uk", "org.uk", "me.uk", "net.uk", "ltd.uk", "plc.uk",
    "com.au", "edu.au", "gov.au", "org.au", "net.au", "co.nz", "ac.nz", "govt.nz",
    "co.jp", "ac.jp", "go.jp", "or.jp", "ne.jp", "co.in", "ac.in", "gov.in",
    "com.br", "com.cn", "com.hk", "com.sg", "com.mx", "co.za", "co.kr", "co.il",
    "com.tr", "com.tw", "com.ar", "com.my", "co.id", "com.ph", "com.vn",
}


class ExaError(Exception):
    """Any failure while querying Exa."""


class ExaConfigError(ExaError):
    """Missing configuration, such as EXA_API_KEY."""


class ExaAuthError(ExaError):
    """Exa rejected the credentials."""


def domain_of(url: str) -> str:
    value = (url or "").strip()
    if not value:
        return ""
    parsed = urlparse(value if "://" in value else "http://" + value)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def registrable_domain(value: str) -> str:
    """Reduce a URL or host to an approximate registrable domain."""
    if not value:
        return ""
    if "://" in value or "/" in value or ":" in value and not re.fullmatch(r"[0-9a-fA-F:]+", value):
        host = domain_of(value)
    else:
        host = value.strip().lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
    if not host:
        return ""
    if re.fullmatch(r"[\d.]+", host) or ":" in host:
        return host
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and ".".join(parts[-2:]) in TWO_PART_SUFFIXES:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


MULTI_PUBLISHER_HOSTS = {
    "doi.org", "dx.doi.org",
    "nih.gov", "ncbi.nlm.nih.gov",
    "sciencedirect.com",
    "springer.com", "springerlink.com",
    "wiley.com",
    "researchgate.net",
    "arxiv.org",
}


def _doi_prefix(text: str) -> str:
    match = re.search(r"10\.(\d{4,9})/", text or "")
    return match.group(1) if match else ""


def independence_key(url: str) -> str:
    """Key used to decide whether two sources are independent.

    Normally the registrable domain. Hosts that carry works from many publishers
    or authors (doi.org, PubMed/PMC on nih.gov, ScienceDirect, Springer, Wiley,
    ResearchGate, arXiv) are split by the underlying DOI registrant prefix,
    journal identifier, or individual work, so distinct publishers are not
    collapsed into one "domain".
    """
    base = registrable_domain(url)
    value = (url or "").strip()
    if not base or not value:
        return base
    parsed = urlparse(value if "://" in value else "http://" + value)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if base not in MULTI_PUBLISHER_HOSTS and host not in MULTI_PUBLISHER_HOSTS:
        return base

    if base in ("doi.org", "dx.doi.org"):
        prefix = _doi_prefix(path)
        return f"doi-prefix:10.{prefix}" if prefix else base

    if base == "nih.gov":
        if "ncbi" not in host and "pubmed" not in host and "/pmc/" not in path.lower():
            return base
        embedded = _doi_prefix(path)
        if embedded:
            return f"doi-prefix:10.{embedded}"
        pmc = re.search(r"/(?:pmc/)?articles/(PMC\d+)", path, flags=re.I)
        if pmc:
            return f"pmc:{pmc.group(1).upper()}"
        pmid = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", host + path)
        if pmid:
            return f"pmid:{pmid.group(1)}"
        return base

    if base == "sciencedirect.com":
        pii = re.search(r"/pii/S?([0-9X]{8})", path, flags=re.I)
        if pii:
            return f"sciencedirect-journal:{pii.group(1).upper()}"
        prefix = _doi_prefix(path)
        return f"doi-prefix:10.{prefix}" if prefix else base

    if base in ("springer.com", "springerlink.com", "wiley.com"):
        prefix = _doi_prefix(path)
        if prefix:
            return f"doi-prefix:10.{prefix}"
        journal = re.search(r"/journal/(\d+)", path)
        if journal:
            return f"{base}:journal:{journal.group(1)}"
        return base

    if base == "researchgate.net":
        pub = re.search(r"/publication/(\d+)", path)
        return f"researchgate:{pub.group(1)}" if pub else base

    if base == "arxiv.org":
        aid = re.search(r"/(?:abs|pdf|html)/([^/?#]+?)(?:v\d+)?(?:\.pdf)?$", path)
        return f"arxiv:{aid.group(1)}" if aid else base

    return base


def normalize_exa_result(item: Dict[str, Any]) -> Dict[str, Any]:
    highlights = item.get("highlights")
    if isinstance(highlights, str):
        highlights = [highlights]
    if not isinstance(highlights, list):
        highlights = []
    clean_highlights = [str(h) for h in highlights if h is not None and str(h).strip()]
    url = str(item.get("url") or "").strip()
    title = str(item.get("title") or url).strip()
    published = item.get("publishedDate") or item.get("published_date") or ""
    author = item.get("author") or ""
    if isinstance(author, list):
        author = ", ".join(str(a) for a in author if a)
    score = item.get("score")
    result: Dict[str, Any] = {
        "url": url,
        "title": title,
        "publishedDate": str(published),
        "author": str(author),
        "highlights": clean_highlights,
        "text": str(item.get("text") or ""),
    }
    if isinstance(score, (int, float)):
        result["score"] = float(score)
    return result


class ExaClient:
    """Small live client for https://api.exa.ai/search."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.exa.ai",
        timeout: int = 30,
        session: Optional[requests.Session] = None,
    ) -> None:
        if not api_key:
            raise ExaConfigError("EXA_API_KEY is not set. Set EXA_API_KEY or use --mock PATH.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

    @classmethod
    def from_env(cls) -> "ExaClient":
        key = (os.environ.get("EXA_API_KEY") or "").strip()
        if not key:
            raise ExaConfigError("No EXA_API_KEY found. Set EXA_API_KEY or use --mock PATH.")
        base = (os.environ.get("EXA_BASE_URL") or "https://api.exa.ai").strip()
        return cls(key, base_url=base)

    def search(self, query: str, type_: str = "auto", num_results: int = 8) -> Dict[str, Any]:
        payload = {
            "query": query,
            "type": type_ if type_ in ("auto", "deep", "keyword", "neural") else "auto",
            "numResults": int(num_results),
            "contents": {"highlights": True},
        }
        headers = {"x-api-key": self.api_key, "Content-Type": "application/json"}
        endpoint = self.base_url + "/search"

        last_status = None
        for attempt in range(2):
            try:
                response = self.session.post(endpoint, json=payload, headers=headers, timeout=self.timeout)
            except requests.Timeout as exc:
                raise ExaError("Exa request timed out.") from exc
            except requests.RequestException as exc:
                raise ExaError(f"Exa request failed ({type(exc).__name__}).") from exc

            last_status = response.status_code
            if last_status in (401, 403):
                raise ExaAuthError(
                    f"Exa rejected the API key (HTTP {last_status}). Check EXA_API_KEY."
                )
            if last_status == 429 or 500 <= last_status < 600:
                if attempt == 0:
                    delay = 1.5
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            delay = max(0.2, min(5.0, float(retry_after)))
                        except ValueError:
                            pass
                    time.sleep(delay)
                    continue
                raise ExaError(f"Exa search failed after one retry (HTTP {last_status}).")
            if last_status >= 400:
                raise ExaError(f"Exa search failed (HTTP {last_status}).")

            try:
                data = response.json()
            except ValueError as exc:
                raise ExaError("Exa returned invalid JSON.") from exc

            raw_results = data.get("results") if isinstance(data, dict) else None
            if not isinstance(raw_results, list):
                raw_results = []
            results = [
                normalize_exa_result(item)
                for item in raw_results
                if isinstance(item, dict) and item.get("url")
            ]
            cost = 0.0
            cost_obj = data.get("costDollars") if isinstance(data, dict) else None
            if isinstance(cost_obj, dict):
                try:
                    cost = float(cost_obj.get("total") or 0.0)
                except (TypeError, ValueError):
                    cost = 0.0
            return {"results": results, "cost": cost}

        raise ExaError(f"Exa search failed (HTTP {last_status}).")


class MockExaClient:
    """Offline client backed by a JSON fixture.

    Fixture shape:
      {"default": [result, ...],
       "queries": [{"match": "substring", "results": [result, ...]}, ...]}
    Every entry whose match substring occurs in the query contributes results.
    """

    def __init__(self, fixture_path: str) -> None:
        path = Path(fixture_path).expanduser()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ExaConfigError(f"Could not read mock fixture: {fixture_path}") from exc
        except ValueError as exc:
            raise ExaConfigError(f"Mock fixture is not valid JSON: {fixture_path}") from exc
        if not isinstance(data, dict):
            raise ExaConfigError("Mock fixture must be a JSON object.")
        self.default = data.get("default") if isinstance(data.get("default"), list) else []
        raw_queries = data.get("queries") if isinstance(data.get("queries"), list) else []
        self.queries = []
        for entry in raw_queries:
            if isinstance(entry, dict) and isinstance(entry.get("results"), list):
                self.queries.append(
                    {"match": str(entry.get("match") or "").lower(), "results": entry["results"]}
                )

    def search(self, query: str, type_: str = "auto", num_results: int = 8) -> Dict[str, Any]:
        low = query.lower()
        collected: List[Dict[str, Any]] = []
        matched = False
        for entry in self.queries:
            needle = entry["match"]
            if needle and needle in low:
                matched = True
                collected.extend(entry["results"])
        if not matched:
            collected.extend(self.default)
        results = [
            normalize_exa_result(item)
            for item in collected
            if isinstance(item, dict) and item.get("url")
        ]
        limit = max(1, int(num_results))
        return {"results": results[:limit], "cost": 0.0}
