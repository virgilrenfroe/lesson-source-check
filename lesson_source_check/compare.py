"""Before-and-after check: compare the claims in an original lesson and an edited version."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .grading import extract_numbers, key_terms

STATUSES = ("kept", "changed", "removed", "added")
CHANGE_TYPES = ("number", "hedge", "scope", "causal", "negation", "wording")

_NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
    "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90",
    "hundred": "100", "thousand": "1000", "million": "1000000", "billion": "1000000000",
    "half": "0.5", "quarter": "0.25", "twice": "2x", "double": "2x", "triple": "3x",
    "dozen": "12",
}

# Hedges and qualifiers that soften how certain or general a statement is.
_HEDGES = (
    "may", "might", "could", "can", "possibly", "possible", "perhaps", "probably",
    "likely", "unlikely", "sometimes", "often", "usually", "generally", "typically",
    "tend", "tends", "tended", "appear", "appears", "seem", "seems", "suggest",
    "suggests", "suggested", "believed", "thought", "approximately", "about",
    "roughly", "around", "nearly", "almost", "estimated", "estimates", "some evidence",
    "in some cases", "in many cases", "partly", "partially", "somewhat", "largely",
    "mostly", "potentially", "reportedly", "allegedly", "it is thought",
)

# Scope words that say how much of a group or how often something holds.
_SCOPE = (
    "all", "every", "always", "never", "none", "no", "most", "many", "some", "few",
    "several", "only", "any", "each", "entire", "entirely", "completely", "fully",
    "mainly", "primarily", "exclusively", "solely", "rarely", "occasionally",
    "frequently", "commonly",
)

_CAUSAL_STRONG = (
    "cause", "causes", "caused", "causing", "lead to", "leads to", "led to",
    "leading to", "result in", "results in", "resulted in", "resulting in",
    "produce", "produces", "produced", "make", "makes", "made", "because of",
    "due to", "trigger", "triggers", "triggered", "determine", "determines",
    "prevent", "prevents", "prevented", "cure", "cures", "cured", "prove", "proves",
    "proven", "responsible for",
)
_CAUSAL_WEAK = (
    "associated with", "association", "linked to", "link between", "linked with",
    "links", "linked", "related to", "correlate", "correlated", "correlation",
    "contribute", "contributes", "contributed", "may contribute", "tied to",
    "connection between", "connected to", "risk factor",
)

_NEGATIONS = ("not", "no", "never", "cannot", "can't", "without", "neither", "nor", "none")


def _words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", (text or "").lower().replace("\u2019", "'"))


def normalize(text: str) -> str:
    return " ".join(_words(text))


def numbers_in(text: str) -> List[str]:
    """Digits and spelled-out numbers, normalized, so 'eight' and '8' compare equal."""
    values = [n.rstrip("0").rstrip(".") if "." in n else n for n in extract_numbers(text)]
    for word in _words(text):
        if word in _NUMBER_WORDS:
            values.append(_NUMBER_WORDS[word])
    return sorted(values)


def _count_phrases(text: str, phrases: Sequence[str]) -> Dict[str, int]:
    low = " " + " ".join(_words(text)) + " "
    counts: Dict[str, int] = {}
    for phrase in phrases:
        n = low.count(" " + phrase + " ")
        if n:
            counts[phrase] = n
    return counts


def _total(counts: Dict[str, int]) -> int:
    return sum(counts.values())


def similarity(a: str, b: str) -> float:
    """Cheap text similarity in [0, 1]: content-term overlap plus character sequence ratio."""
    ta, tb = set(key_terms(a)), set(key_terms(b))
    union = ta | tb
    jaccard = len(ta & tb) / len(union) if union else 0.0
    ratio = SequenceMatcher(None, normalize(a), normalize(b)).ratio()
    return 0.6 * jaccard + 0.4 * ratio


def describe_change(original: str, edited: str) -> Tuple[List[str], str]:
    """Describe how an edited claim differs from its original wording.

    Returns (change_types, note). It describes the difference only; it does not
    say which wording is right.
    """
    types: List[str] = []
    notes: List[str] = []

    nums_o, nums_e = numbers_in(original), numbers_in(edited)
    if nums_o != nums_e:
        types.append("number")
        gone = sorted(set(nums_o) - set(nums_e))
        new = sorted(set(nums_e) - set(nums_o))
        if gone and new:
            notes.append("number changed (" + ", ".join(gone) + " -> " + ", ".join(new) + ")")
        elif gone:
            notes.append("number removed (" + ", ".join(gone) + ")")
        else:
            notes.append("number added (" + ", ".join(new) + ")")

    hedge_o, hedge_e = _count_phrases(original, _HEDGES), _count_phrases(edited, _HEDGES)
    if _total(hedge_e) > _total(hedge_o):
        added = sorted(set(hedge_e) - set(hedge_o)) or sorted(hedge_e)
        types.append("hedge")
        notes.append("hedge/qualifier added (" + ", ".join('"' + h + '"' for h in added) + ")")
    elif _total(hedge_e) < _total(hedge_o):
        gone = sorted(set(hedge_o) - set(hedge_e)) or sorted(hedge_o)
        types.append("hedge")
        notes.append("hedge/qualifier removed (" + ", ".join('"' + h + '"' for h in gone) + ")")

    scope_o, scope_e = _count_phrases(original, _SCOPE), _count_phrases(edited, _SCOPE)
    if set(scope_o) != set(scope_e):
        types.append("scope")
        gone = sorted(set(scope_o) - set(scope_e))
        new = sorted(set(scope_e) - set(scope_o))
        parts = []
        if gone:
            parts.append("removed " + ", ".join('"' + s + '"' for s in gone))
        if new:
            parts.append("added " + ", ".join('"' + s + '"' for s in new))
        notes.append("scope changed (" + "; ".join(parts) + ")")

    strong_o = _total(_count_phrases(original, _CAUSAL_STRONG))
    strong_e = _total(_count_phrases(edited, _CAUSAL_STRONG))
    weak_o = _total(_count_phrases(original, _CAUSAL_WEAK))
    weak_e = _total(_count_phrases(edited, _CAUSAL_WEAK))
    if (strong_o, weak_o) != (strong_e, weak_e) and (strong_o or weak_o or strong_e or weak_e):
        types.append("causal")
        if strong_o and not strong_e and weak_e:
            notes.append("causal wording softened (cause -> association)")
        elif weak_o and not weak_e and strong_e:
            notes.append("causal wording strengthened (association -> cause)")
        elif (strong_o + weak_o) and not (strong_e + weak_e):
            notes.append("causal wording removed")
        elif (strong_e + weak_e) and not (strong_o + weak_o):
            notes.append("causal wording added")
        else:
            notes.append("causal wording changed")

    neg_o = _total(_count_phrases(original, _NEGATIONS))
    neg_e = _total(_count_phrases(edited, _NEGATIONS))
    if (neg_o == 0) != (neg_e == 0):
        types.append("negation")
        notes.append("negation added" if neg_e else "negation removed")

    if not types:
        types.append("wording")
        notes.append("wording changed")
    return types, "; ".join(notes)


def align_heuristic(
    original: Sequence[str],
    edited: Sequence[str],
    threshold: float = 0.45,
) -> List[Dict[str, Any]]:
    """Greedy one-to-one alignment by text similarity.

    Returns pairs {"original": i or None, "edited": j or None, "similarity": float}.
    """
    scored: List[Tuple[float, int, int]] = []
    for i, a in enumerate(original):
        for j, b in enumerate(edited):
            s = similarity(a, b)
            if s >= threshold:
                scored.append((s, i, j))
    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    used_o, used_e = set(), set()
    pairs: List[Dict[str, Any]] = []
    for s, i, j in scored:
        if i in used_o or j in used_e:
            continue
        used_o.add(i)
        used_e.add(j)
        pairs.append({"original": i, "edited": j, "similarity": round(s, 3)})
    for i in range(len(original)):
        if i not in used_o:
            pairs.append({"original": i, "edited": None, "similarity": None})
    for j in range(len(edited)):
        if j not in used_e:
            pairs.append({"original": None, "edited": j, "similarity": None})
    return pairs


def _is_same(a: str, b: str) -> bool:
    return normalize(a) == normalize(b)


def build_entries(
    original: Sequence[str],
    edited: Sequence[str],
    pairs: Sequence[Dict[str, Any]],
    llm_notes: Optional[Dict[Tuple[int, int], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Turn aligned pairs into report entries with a status and change description."""
    entries: List[Dict[str, Any]] = []
    for pair in pairs:
        i, j = pair.get("original"), pair.get("edited")
        entry: Dict[str, Any] = {
            "original_index": i,
            "edited_index": j,
            "original": original[i] if i is not None else None,
            "edited": edited[j] if j is not None else None,
            "similarity": pair.get("similarity"),
        }
        if i is not None and j is not None:
            if _is_same(original[i], edited[j]):
                entry["status"] = "kept"
                entry["change_types"] = []
                entry["change"] = ""
            else:
                entry["status"] = "changed"
                types, note = describe_change(original[i], edited[j])
                llm = (llm_notes or {}).get((i, j))
                if llm:
                    llm_types = [t for t in (llm.get("change_types") or []) if t in CHANGE_TYPES]
                    # Keep rule-detected types (numbers, hedges) and add any the LLM saw.
                    merged = list(types)
                    for t in llm_types:
                        if t not in merged and not (t == "wording"):
                            merged.append(t)
                    if len(merged) > 1 and "wording" in merged:
                        merged.remove("wording")
                    types = merged
                    if llm.get("note") and types == ["wording"]:
                        note = str(llm["note"]).strip() or note
                entry["change_types"] = types
                entry["change"] = note
        elif i is not None:
            entry["status"] = "removed"
            entry["change_types"] = []
            entry["change"] = "not found in the edited version"
        else:
            entry["status"] = "added"
            entry["change_types"] = []
            entry["change"] = "not in the original version"
        entries.append(entry)

    status_order = {"removed": 0, "changed": 1, "kept": 2, "added": 3}

    def sort_key(e: Dict[str, Any]) -> Tuple[int, int, int]:
        if e["original_index"] is not None:
            return (0, e["original_index"], 0)
        return (1, e["edited_index"] or 0, status_order[e["status"]])

    entries.sort(key=sort_key)
    return entries


COMPARE_CAVEAT = (
    "This report describes how the edited version differs from the original. It does not say which "
    "version is right. A claim marked \"removed\" was not found among the edited version's claims; "
    "check the edited lesson before restoring it. Source grades, when present, describe only what "
    "the searches found, and \"not found\" does not mean a claim is false."
)


def _extract(text: str, llm_client: Optional[Any], max_claims: int) -> Tuple[List[str], str]:
    from .claims import extract_claims_heuristic

    if llm_client is not None:
        try:
            extracted = llm_client.extract_claims(text, max_claims=max_claims)
            if isinstance(extracted, list):
                return [str(c).strip() for c in extracted if str(c).strip()][:max_claims], "llm"
        except Exception:
            pass
    return extract_claims_heuristic(text, max_claims=max_claims), "heuristic"


def compare_lessons(
    original_input: str,
    edited_input: str,
    out_dir: str = ".",
    name: Optional[str] = None,
    check_sources: bool = False,
    mock: Optional[str] = None,
    deep: bool = False,
    searches_per_claim: int = 4,
    num_results: int = 8,
    max_claims: int = 40,
    use_llm: bool = True,
    json_only: bool = False,
    client: Optional[Any] = None,
    llm_client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Compare claims in an original lesson and an edited version; write reports."""
    import json as _json
    from datetime import datetime, timezone
    from pathlib import Path

    from . import __version__
    from .core import _aggregate_method, _llm_summary, grade_claim_list
    from .exa import ExaClient, MockExaClient
    from .llm import LLMClient
    from .loader import load_lesson
    from .report import write_compare_reports

    original = load_lesson(original_input)
    edited = load_lesson(edited_input)

    if llm_client is None and use_llm:
        llm_client = LLMClient.from_env()

    if check_sources and client is None:
        if mock:
            client = MockExaClient(mock)
        else:
            client = ExaClient.from_env()

    original_claims, ext_o = _extract(original.text, llm_client, max_claims)
    edited_claims, ext_e = _extract(edited.text, llm_client, max_claims)

    alignment_method = "text similarity"
    pairs: Optional[List[Dict[str, Any]]] = None
    llm_notes: Dict[Tuple[int, int], Dict[str, Any]] = {}
    if llm_client is not None and original_claims and edited_claims:
        try:
            pairs = llm_client.align_claims(original_claims, edited_claims)
            alignment_method = "llm"
            for pair in pairs:
                if pair.get("original") is not None and pair.get("edited") is not None:
                    llm_notes[(pair["original"], pair["edited"])] = pair
        except Exception:
            pairs = None
    if pairs is None:
        pairs = align_heuristic(original_claims, edited_claims)
        alignment_method = "text similarity"

    # Record similarity for LLM pairs too, as a transparent signal.
    for pair in pairs:
        if pair.get("similarity") is None and pair.get("original") is not None and pair.get("edited") is not None:
            pair["similarity"] = round(similarity(original_claims[pair["original"]], edited_claims[pair["edited"]]), 3)

    entries = build_entries(original_claims, edited_claims, pairs, llm_notes)

    total_cost = 0.0
    searches_run = 0
    grading_methods: List[str] = []
    checked = 0
    if check_sources:
        targets = [e for e in entries if e["status"] in ("changed", "added")]
        texts = [e["edited"] for e in targets]
        exclude = {d for d in (original.source_domain, edited.source_domain) if d}
        graded, total_cost, searches_run, grading_methods = grade_claim_list(
            texts,
            client,
            llm_client,
            exclude_domains=exclude,
            deep=deep,
            searches_per_claim=searches_per_claim,
            num_results=num_results,
        )
        for entry, grade in zip(targets, graded):
            entry["source_check"] = {
                "checked_wording": "edited",
                "grade": grade["grade"],
                "note": grade["note"],
                "counts": grade["counts"],
                "grading_method": grade["grading_method"],
                "sources": grade["sources"],
            }
        checked = len(targets)

    summary = {status: 0 for status in STATUSES}
    for entry in entries:
        summary[entry["status"]] += 1

    basename_raw = name if name else f"{original.name}-vs-{edited.name}"
    basename = Path(str(basename_raw)).name.strip() or "compare"
    if basename in (".", ".."):
        basename = "compare"
    if not basename.endswith(".compare"):
        basename = basename + ".compare"

    extraction = ext_o if ext_o == ext_e else "mixed"
    result: Dict[str, Any] = {
        "version": __version__,
        "report_type": "compare",
        "original": {"value": original_input, "name": original.name, "source_url": original.source_url},
        "edited": {"value": edited_input, "name": edited.name, "source_url": edited.source_url},
        "output_basename": basename,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "mode": {
            "exa": ("mock" if mock else "live") if check_sources else "not used",
            "llm": llm_client is not None,
            "extraction": extraction,
            "alignment": alignment_method,
            "grading": _aggregate_method(grading_methods, llm_client is not None) if check_sources else "not used",
        },
        "options": {
            "check_sources": bool(check_sources),
            "deep": bool(deep),
            "searches_per_claim": int(searches_per_claim),
            "num_results": int(num_results),
            "max_claims": int(max_claims),
        },
        "summary": summary,
        "claims_in_original": len(original_claims),
        "claims_in_edited": len(edited_claims),
        "source_checked_claims": checked,
        "entries": entries,
        "searches_run": searches_run,
        "exa_cost_usd": round(total_cost, 8),
        "llm": _llm_summary(llm_client),
        "caveat": COMPARE_CAVEAT,
    }

    paths = write_compare_reports(result, out_dir=out_dir, basename=basename, json_only=json_only)
    result["outputs"] = paths
    json_path = Path(paths["json"])
    json_path.write_text(_json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result
