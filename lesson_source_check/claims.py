"""Heuristic extraction of checkable factual claims from lesson prose."""

from __future__ import annotations

import re
from typing import List

_ABBREVIATIONS = (
    "e.g.", "i.e.", "U.S.", "U.K.", "Ph.D.", "Dr.", "Mr.", "Mrs.", "Ms.", "Prof.",
    "vs.", "etc.", "Fig.", "No.", "St.", "Jr.", "Sr.", "Inc.", "Ltd.", "Co.",
    "approx.", "al.", "Vol.", "pp.",
)

_IMPERATIVE = re.compile(
    r"^(try|click|read|open|write|discuss|calculate|measure|watch|use|answer|explain|"
    r"compare|list|describe|imagine|consider|note|remember|visit|download|choose|define|"
    r"identify|label|draw|solve|complete|think|look at|talk about|repeat|practice|"
    r"please|find|check|circle|underline|match|order|rank|predict)\b",
    re.I,
)

_OPINION = (
    "i think", "i believe", "in my opinion", "in my view", "arguably", "it seems to me",
    "we think", "we believe", "should probably", "the best ", "my favorite", "is boring",
    "is beautiful", "is amazing", "we should", "students should",
)

_VERBS = re.compile(
    r"\b(is|are|was|were|has|have|had|contains?|causes?|increases?|increased|reduces?|reduced|"
    r"travels?|boils?|boiled|freezes?|melts?|equals?|measures?|weighs?|orbits?|reported|reports?|"
    r"found|finds?|estimates?|estimated|shows?|showed|suggests?|suggested|lost|loses?|gains?|"
    r"gained|swallows?|swallowed|produces?|requires?|includes?|consists?|lasts?|takes?|reaches?|"
    r"remains?|occurs?|lives?|grows?|becomes?|makes?|uses?|needs?|protects?|prevents?|"
    r"improves?|lowers?|raises?|turns?|covers?|spans?|stands?|rises?|falls?|kills?|cures?|"
    r"helps?|holds?|represents?|accounts?|varies|depend(?:s)?|links?|associated|"
    r"based|located|known|estimated)\b",
    re.I,
)

_UNITS = re.compile(
    r"(\d|%|\bpercent\b|\bdegrees?\b|\bcelsius\b|\bfahrenheit\b|\bkelvin\b|\bmeters?\b|"
    r"\bmetres?\b|\bkilometers?\b|\bkilometres?\b|\bcentimeters?\b|\bmillimeters?\b|"
    r"\bmiles?\b|\bfeet\b|\binches?\b|\bgrams?\b|\bkilograms?\b|\bmilligrams?\b|"
    r"\bpounds?\b|\bounces?\b|\bliters?\b|\blitres?\b|\bmilliliters?\b|\bseconds?\b|"
    r"\bminutes?\b|\bhours?\b|\bdays?\b|\bweeks?\b|\bmonths?\b|\byears?\b|\bmillion\b|"
    r"\bbillion\b|\btrillion\b|\bdozens?\b|\bthousands?\b|\bhalf\b|\btwice\b)",
    re.I,
)


def split_sentences(text: str) -> List[str]:
    """Split prose into sentences while protecting decimals and common abbreviations."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\u2024", text)
    for abbr in _ABBREVIATIONS:
        protected = protected.replace(abbr, abbr[:-1] + "\u2024")
    parts = re.split(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])", protected)
    if len(parts) == 1:
        parts = re.split(r"(?<=[.!?])\s+", protected)
    return [part.replace("\u2024", ".").strip() for part in parts if part.strip()]


def is_checkable_sentence(sentence: str) -> bool:
    """Return True if a sentence looks like a checkable factual statement."""
    s = sentence.strip()
    if len(s) < 12 or not re.search(r"[A-Za-z]", s):
        return False
    if s.endswith("?"):
        return False
    low = s.lower()
    if _IMPERATIVE.match(low):
        return False
    if any(phrase in low for phrase in _OPINION):
        return False
    if low.rstrip().endswith(":") and not re.search(r"\d", low):
        return False
    # Unpunctuated short lines are almost always headings or labels.
    if s[-1] not in ".!\"')”’" and len(s.split()) <= 10:
        return False
    has_number = bool(re.search(r"\d", s))
    has_unit = bool(_UNITS.search(s))
    has_verb = bool(_VERBS.search(s))
    return has_number or has_unit or has_verb


def extract_claims_heuristic(text: str, max_claims: int = 25) -> List[str]:
    """Extract checkable sentences using simple rules; keeps original sentence wording."""
    claims: List[str] = []
    seen = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("#", "```", "~~~", "|")):
            continue
        if re.match(r"^[-*_=]{3,}$", line):
            continue
        line = re.sub(r"^>\s*", "", line)
        line = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line)
        for sentence in split_sentences(line):
            s = sentence.strip()
            if s.startswith(("\"", "'", "“")):
                s = s.strip("\"'“”")
            if not is_checkable_sentence(s):
                continue
            key = re.sub(r"\s+", " ", s.lower()).strip()
            if key in seen:
                continue
            seen.add(key)
            claims.append(s)
            if len(claims) >= max_claims:
                return claims
    return claims[:max_claims]
