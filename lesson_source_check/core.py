"""Orchestration for Lesson Source Check."""

from __future__ import annotations

import re

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import __version__
from .claims import extract_claims_heuristic
from .exa import ExaClient, ExaConfigError, MockExaClient, independence_key, registrable_domain
from .grading import (
    ALLOWED_STANCES,
    GRADES,
    STANCE_ORDER,
    classify_sources,
    grade_claim,
    numbers_match,
    overlap_score,
)
from .llm import LLMClient
from .loader import load_lesson
from .report import CAVEAT, write_reports

# (key, report label, query builder, Exa type)
_BASE_INTENTS: Tuple[Tuple[str, str, Any, str], ...] = (
    (
        "support",
        "supporting / original source",
        lambda claim: claim,
        "auto",
    ),
    (
        "study",
        "original study / research",
        lambda claim: f"{claim} original study research paper",
        "auto",
    ),
    (
        "replication",
        "later or replicating research",
        lambda claim: f"{claim} replication meta-analysis follow-up study",
        "auto",
    ),
    (
        "opposing",
        "opposing evidence and critiques",
        lambda claim: (
            f"{claim} criticism OR disputed OR questioned OR debunked OR "
            "contradictory evidence OR experts disagree"
        ),
        "auto",
    ),
)
_DEEP_INTENT = (
    "deep",
    "deep systematic review",
    lambda claim: f"{claim} systematic review of the evidence",
    "deep",
)


def build_intents(claim: str, searches_per_claim: int = 4, deep: bool = False) -> List[Dict[str, Any]]:
    count = max(3, min(4, int(searches_per_claim)))
    chosen = list(_BASE_INTENTS[:count])
    if deep:
        chosen.append(_DEEP_INTENT)
    intents = []
    for key, label, builder, search_type in chosen:
        intents.append(
            {"key": key, "label": label, "query": builder(claim), "type": search_type}
        )
    return intents


def _quality(claim: str, item: Dict[str, Any]) -> float:
    text = " ".join([str(item.get("title") or "")] + [str(h) for h in (item.get("highlights") or [])])
    score = overlap_score(claim, text)
    if numbers_match(claim, text):
        score += 0.25
    raw_score = item.get("score")
    if isinstance(raw_score, (int, float)):
        score += float(raw_score) * 0.01
    return score


def dedupe_sources(
    claim: str,
    raw_results: Sequence[Dict[str, Any]],
    exclude_domains: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Keep the best result per registrable domain, preserving first-seen order."""
    excluded = {d for d in (exclude_domains or set()) if d}
    best: Dict[str, Tuple[float, Dict[str, Any]]] = {}
    for raw in raw_results:
        url = str(raw.get("url") or "").strip()
        host_domain = registrable_domain(url)
        domain = independence_key(url)
        if not domain or domain in excluded or host_domain in excluded:
            continue
        item = dict(raw)
        item["domain"] = domain
        item["host_domain"] = host_domain
        score = _quality(claim, item)
        if domain not in best or score > best[domain][0]:
            best[domain] = (score, item)
    kept = [pair[1] for pair in best.values()]
    # The same work is often hosted twice (for example PubMed and the publisher's
    # DOI link). Count identical titles once.
    seen_titles: Set[str] = set()
    unique: List[Dict[str, Any]] = []
    for item in kept:
        title_key = re.sub(r"[^a-z0-9]+", " ", str(item.get("title") or "").lower()).strip()
        title_key = re.sub(r"\s+(pubmed|pmc)$", "", title_key)
        if len(title_key) >= 12 and title_key in seen_titles:
            continue
        if len(title_key) >= 12:
            seen_titles.add(title_key)
        unique.append(item)
    return unique


def _public_source(source: Dict[str, Any]) -> Dict[str, Any]:
    highlights = source.get("highlights") or []
    snippet = str(highlights[0]) if highlights else str(source.get("text") or "")[:240]
    return {
        "title": source.get("title") or source.get("url") or "",
        "domain": source.get("domain") or "",
        "url": source.get("url") or "",
        "publishedDate": source.get("publishedDate") or "",
        "author": source.get("author") or "",
        "stance": source.get("stance") or "unrelated",
        "found_by": source.get("found_by") or "",
        "search_intent": source.get("search_intent") or "",
        "search_query": source.get("search_query") or "",
        "note": source.get("note") or "",
        "snippet": snippet,
    }


def _aggregate_method(methods: List[str], has_llm: bool) -> str:
    if not methods:
        return "llm" if has_llm else "heuristic"
    unique = set(methods)
    if unique == {"llm"}:
        return "llm"
    if unique == {"heuristic"}:
        return "heuristic"
    return "mixed"


def _llm_summary(llm_client: Optional[Any]) -> Optional[Dict[str, Any]]:
    if llm_client is None:
        return None
    usage = dict(getattr(llm_client, "usage", {}) or {})
    if "cost_usd" in usage:
        usage["cost_usd"] = round(float(usage["cost_usd"] or 0.0), 8)
    return {
        "provider": getattr(llm_client, "provider", "openai-compatible"),
        "model": getattr(llm_client, "model", ""),
        **usage,
    }


def grade_claim_list(
    claims: Sequence[str],
    client: Any,
    llm_client: Optional[Any],
    exclude_domains: Optional[Set[str]] = None,
    deep: bool = False,
    searches_per_claim: int = 4,
    num_results: int = 8,
) -> Tuple[List[Dict[str, Any]], float, int, List[str]]:
    """Search and grade each claim. Returns (entries, exa_cost, searches_run, grading_methods)."""
    total_cost = 0.0
    searches_run = 0
    grading_methods: List[str] = []
    claim_entries: List[Dict[str, Any]] = []

    for claim in claims:
        intents = build_intents(claim, searches_per_claim=searches_per_claim, deep=deep)
        raw_results: List[Dict[str, Any]] = []
        for intent in intents:
            response = client.search(
                intent["query"], type_=intent["type"], num_results=num_results
            )
            searches_run += 1
            try:
                total_cost += float(response.get("cost") or 0.0)
            except (TypeError, ValueError):
                pass
            for raw_item in response.get("results") or []:
                item = dict(raw_item)
                item["search_intent"] = intent["key"]
                item["found_by"] = intent["label"]
                item["search_query"] = intent["query"]
                raw_results.append(item)

        kept = dedupe_sources(claim, raw_results, exclude_domains=exclude_domains)
        classified, method = classify_sources(claim, kept, llm_client=llm_client)
        grading_methods.append(method)
        classified.sort(key=lambda s: STANCE_ORDER.get(s.get("stance"), 9))
        grade, note, counts = grade_claim(claim, classified)
        claim_entries.append(
            {
                "claim": claim,
                "grade": grade,
                "note": note,
                "counts": counts,
                "grading_method": method,
                "sources": [_public_source(s) for s in classified],
            }
        )

    return claim_entries, total_cost, searches_run, grading_methods


def check_lesson(
    input_value: str,
    out_dir: str = ".",
    name: Optional[str] = None,
    mock: Optional[str] = None,
    deep: bool = False,
    searches_per_claim: int = 4,
    num_results: int = 8,
    max_claims: int = 25,
    use_llm: bool = True,
    json_only: bool = False,
    quiet: bool = False,
    client: Optional[Any] = None,
    llm_client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Load a lesson, check its claims, write reports and return the JSON structure."""
    loaded = load_lesson(input_value)

    if client is None:
        if mock:
            client = MockExaClient(mock)
        else:
            client = ExaClient.from_env()

    if llm_client is None and use_llm:
        llm_client = LLMClient.from_env()

    claims: Optional[List[str]] = None
    extraction_method = "heuristic"
    if llm_client is not None:
        try:
            extracted = llm_client.extract_claims(loaded.text, max_claims=max_claims)
            if isinstance(extracted, list):
                claims = [str(c).strip() for c in extracted if str(c).strip()][:max_claims]
                extraction_method = "llm"
        except Exception:
            claims = None
    if claims is None:
        claims = extract_claims_heuristic(loaded.text, max_claims=max_claims)
        extraction_method = "heuristic"

    exclude_domains: Set[str] = set()
    if loaded.source_domain:
        exclude_domains.add(loaded.source_domain)

    claim_entries, total_cost, searches_run, grading_methods = grade_claim_list(
        claims,
        client,
        llm_client,
        exclude_domains=exclude_domains,
        deep=deep,
        searches_per_claim=searches_per_claim,
        num_results=num_results,
    )

    summary = {grade: 0 for grade in GRADES}
    for entry in claim_entries:
        summary[entry["grade"]] = summary.get(entry["grade"], 0) + 1

    basename_raw = name if name else loaded.name
    basename = Path(str(basename_raw)).name.strip() or "lesson"
    if basename in (".", ".."):
        basename = "lesson"

    result: Dict[str, Any] = {
        "version": __version__,
        "input": {
            "value": input_value,
            "name": loaded.name,
            "source_url": loaded.source_url,
        },
        "output_basename": basename,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "mode": {
            "exa": "mock" if mock else "live",
            "llm": llm_client is not None,
            "extraction": extraction_method,
            "grading": _aggregate_method(grading_methods, llm_client is not None),
        },
        "options": {
            "deep": bool(deep),
            "searches_per_claim": int(searches_per_claim),
            "num_results": int(num_results),
            "max_claims": int(max_claims),
        },
        "summary": summary,
        "claims": claim_entries,
        "searches_run": searches_run,
        "exa_cost_usd": round(total_cost, 8),
        "llm": _llm_summary(llm_client),
        "caveat": CAVEAT,
    }

    paths = write_reports(result, out_dir=out_dir, basename=basename, json_only=json_only)
    result["outputs"] = paths
    # Rewrite JSON so that the structured report records its own paths.
    json_path = Path(paths["json"])
    import json as _json

    json_path.write_text(_json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result
