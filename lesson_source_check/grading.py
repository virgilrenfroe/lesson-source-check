"""Evidence classification and grading rules."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

ALLOWED_STANCES = ("supports", "contradicts", "qualifies", "unrelated")
GRADES = ("well supported", "contested", "partly supported", "not found")
STANCE_ORDER = {"supports": 0, "contradicts": 1, "qualifies": 2, "unrelated": 3}

_STOPWORDS = set(
    """a an the and or but if then than so because as of at by for from in into on onto to with
    within without over under about above below between among through during before after up down
    out off again further once here there when where why how all any both each few more most other
    some such no nor not only own same too very can will just should now is are was were be been
    being have has had do does did doing would could ought i you he she it we they them his her
    its our their this that these those what which who whom whose also may might must shall""".split()
)

_CONTRADICTION_CUES = (
    "no evidence", "not supported", "unsupported", "debunk", "disputed", "dispute",
    "critics", "criticism", "criticized", "criticised", "criticize", "criticise",
    "flawed", "methodological flaw", "methodological concern", "methodological limitation",
    "methodological issue", "failed to replicate", "failure to replicate", "did not replicate",
    "not replicate", "overstated", "overstates", "misleading", "retraction", "retracted",
    "contrary", "did not find", "does not find", "no association", "no link",
    "refute", "refuted", "challenged", "contradict", "contradicts", "contradictory",
    "overestimated", "overestimate", "exaggerated", "unfounded", "weak evidence",
    "under fire", "cast doubt", "casts doubt", "casting doubt", "doubt cast", "doubts about",
    "questioned", "questioned the", "questions the", "questioning the", "questions are being raised",
    "question the validity", "questioning the validity", "skeptical", "sceptical",
    "contamination", "duplicated image", "duplicate image",
)

# Dispute wording in a TITLE is a good sign the source examines or challenges the claim.
_TITLE_DISPUTE_CUES = (
    "dispute", "doubt", "debunk", "under fire", "challeng", "critic",
    "debate", "controvers", "duplicated", "really have", "really in",
)

_QUALIFY_CUES = (
    "limited evidence", "limited data", "preliminary", "small sample", "small study",
    "mixed evidence", "mixed results", "uncertain", "not yet", "further research",
    "more research", "needs more", "observational", "cannot prove", "does not prove",
    "doesn't prove", "rough estimate", "not peer reviewed", "not peer-reviewed",
    "conference abstract", "requires replication", "require replication",
)


def _stem(word: str) -> str:
    w = word.lower().strip("'")
    if w.endswith("'s"):
        w = w[:-2]
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def key_terms(text: str) -> List[str]:
    words = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", (text or "").lower())
    terms: List[str] = []
    for word in words:
        if word in _STOPWORDS or len(word) < 2:
            continue
        if any(ch.isdigit() for ch in word):
            terms.append(word)
        else:
            terms.append(_stem(word))
    return terms


def extract_numbers(text: str) -> List[str]:
    found = re.findall(r"\d+(?:[.,]\d+)?", text or "")
    return [n.replace(",", "") for n in found]


def _non_year_numbers(numbers: List[str]) -> set:
    result = set()
    for n in numbers:
        if re.fullmatch(r"\d{4}", n) and 1900 <= int(n) <= 2100:
            continue
        result.add(n)
    return result


def overlap_score(claim: str, text: str) -> float:
    c = set(key_terms(claim))
    if not c:
        return 0.0
    t = set(key_terms(text))
    return len(c & t) / float(len(c))


def numbers_match(claim: str, text: str) -> bool:
    return bool(set(extract_numbers(claim)) & set(extract_numbers(text)))


def _source_text(source: Dict[str, Any]) -> str:
    parts = [str(source.get("title") or "")]
    highlights = source.get("highlights") or []
    if isinstance(highlights, str):
        highlights = [highlights]
    parts.extend(str(h) for h in highlights if h)
    if len(parts) == 1 and source.get("text"):
        parts.append(str(source.get("text"))[:2000])
    return "\n".join(parts)


def _has_cue(low: str, cues: Tuple[str, ...]) -> bool:
    return any(cue in low for cue in cues)


def _classify_one(claim: str, source_text: str, domain: str) -> Tuple[str, str]:
    low = source_text.lower()
    c_terms = set(key_terms(claim))
    t_terms = set(key_terms(source_text))
    matched = c_terms & t_terms
    overlap = (len(matched) / float(len(c_terms))) if c_terms else 0.0

    c_nums = set(extract_numbers(claim))
    t_nums = set(extract_numbers(source_text))
    num_match = bool(c_nums & t_nums)
    c_qty = _non_year_numbers(list(c_nums))
    t_qty = _non_year_numbers(list(t_nums))
    mismatch = bool(c_qty and t_qty and not (c_qty & t_qty))

    contradiction = _has_cue(low, _CONTRADICTION_CUES)
    qualification = _has_cue(low, _QUALIFY_CUES)
    title = (source_text.split("\n", 1)[0] or "").lower()
    title_dispute = _has_cue(title, _TITLE_DISPUTE_CUES)

    relevant = (
        overlap >= 0.30
        or (num_match and overlap >= 0.15)
        or (overlap >= 0.20 and (contradiction or qualification or title_dispute))
    )
    if not relevant:
        return "unrelated", ""

    if contradiction or (title_dispute and overlap >= 0.20):
        return "contradicts", f"{domain} disputes, questions or examines criticism of the claim."
    # A different number in a source is not treated as a caveat: excerpts often
    # contain years, page numbers or the same value in other units.
    if qualification and overlap >= 0.25:
        return "qualifies", f"{domain} partly supports the claim but adds caveats."
    if overlap >= 0.34 or len(matched) >= 4 or (num_match and overlap >= 0.20):
        return "supports", f"{domain} is consistent with the claim."
    return "unrelated", ""


def classify_heuristic(claim: str, sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    classified: List[Dict[str, Any]] = []
    for source in sources:
        item = dict(source)
        domain = str(item.get("domain") or "")
        stance, note = _classify_one(claim, _source_text(item), domain)
        item["stance"] = stance
        item["note"] = note
        classified.append(item)
    return classified


def _safe_note(note: str) -> str:
    cleaned = re.sub(
        r"\b(false|incorrect|wrong|debunked|debunk)\b",
        "disputed",
        str(note or ""),
        flags=re.I,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:260]


def classify_sources(
    claim: str,
    sources: List[Dict[str, Any]],
    llm_client: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """Classify sources with the LLM when available, falling back to heuristics."""
    if llm_client is not None:
        try:
            assessments = llm_client.grade_sources(claim, sources)
            if not isinstance(assessments, list) or len(assessments) != len(sources):
                raise ValueError("assessment count mismatch")
            classified: List[Dict[str, Any]] = []
            for source, assessment in zip(sources, assessments):
                stance = str(assessment.get("stance") or "").strip().lower()
                if stance not in ALLOWED_STANCES:
                    raise ValueError("invalid stance")
                item = dict(source)
                item["stance"] = stance
                note = _safe_note(assessment.get("note") or "")
                if not note:
                    fallback = classify_heuristic(claim, [source])[0]
                    note = fallback.get("note") or ""
                item["note"] = note
                classified.append(item)
            return classified, "llm"
        except Exception:
            pass
    return classify_heuristic(claim, sources), "heuristic"


def count_stances(sources: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {stance: 0 for stance in ALLOWED_STANCES}
    seen_domains = set()
    for source in sources:
        domain = str(source.get("domain") or source.get("url") or "")
        if domain in seen_domains:
            continue
        seen_domains.add(domain)
        stance = source.get("stance")
        if stance in counts:
            counts[stance] += 1
    return counts


def grade_claim(claim: str, sources: List[Dict[str, Any]]) -> Tuple[str, str, Dict[str, int]]:
    """Return (grade, one-line note, counts of independent domains by stance)."""
    counts = count_stances(sources)
    supports = counts["supports"]
    contradicts = counts["contradicts"]
    qualifies = counts["qualifies"]

    if supports == 0:
        grade = "not found"
        if contradicts:
            note = (
                f"No supporting domain was found; {contradicts} independent domain(s) "
                "dispute or question the claim."
            )
        else:
            note = "No relevant supporting source was found by these searches."
    elif contradicts == 1 and supports >= 3:
        # A single dissenting domain against three or more independent supporting
        # domains is shown as a caveat, not as a contested grade.
        grade = "well supported"
        note = (
            f"{supports} independent domains support the claim; 1 domain questions "
            "or disputes it (see sources), which is not enough to call it contested."
        )
    elif (contradicts >= 1 and supports >= 1) or (contradicts >= 1 and qualifies >= 1):
        grade = "contested"
        note = (
            f"{supports} independent domain(s) support the claim while {contradicts} "
            "contradict or dispute it; the evidence is contested."
        )
    elif supports >= 3 and contradicts == 0:
        grade = "well supported"
        note = (
            f"{supports} independent domains support the claim, with no contradicting "
            "source found."
        )
    else:
        grade = "partly supported"
        if supports < 3:
            note = (
                f"{supports} independent domain(s) support the claim, but that is not "
                f"enough for solid confirmation; {qualifies} source(s) add caveats."
            )
        else:
            note = (
                f"{supports} independent domains support the claim, but {qualifies} "
                "source(s) add qualifications."
            )
    return grade, note, counts
