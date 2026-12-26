"""Optional OpenAI-compatible chat client for claim extraction and grading."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

import requests


XAI_DEFAULT_MODEL = "grok-4.5"


class LLMError(Exception):
    """Raised when the optional LLM cannot be used or returns unusable content."""


def _parse_json(content: str) -> Any:
    if not isinstance(content, str) or not content.strip():
        raise LLMError("LLM returned an empty response.")
    text = content.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
    if not starts:
        raise LLMError("LLM returned invalid JSON.")
    start = min(starts)
    for closing in ("]", "}"):
        end = text.rfind(closing)
        if end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    raise LLMError("LLM returned invalid JSON.")


def _trim(text: str, limit: int) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


class LLMClient:
    """Minimal client for an OpenAI-compatible /chat/completions endpoint."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        timeout: int = 90,
        session: Optional[requests.Session] = None,
        provider: str = "openai-compatible",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.session = session or requests.Session()
        self.provider = provider
        self.usage: Dict[str, Any] = {
            "calls": 0,
            "failed_calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cached_tokens": 0,
            "cost_usd": 0.0,
            "cost_reported": False,
        }

    @classmethod
    def from_env(cls, enabled: bool = True) -> Optional["LLMClient"]:
        """Pick an LLM from the environment, or return None (heuristic fallback).

        Order: LLM_API_KEY / OPENAI_API_KEY (OpenAI-compatible, LLM_BASE_URL and
        LLM_MODEL respected), then XAI_API_KEY / XAI_EVAL_KEY (xAI Grok,
        https://api.x.ai/v1, default model grok-4.20-0309-non-reasoning).
        """
        if not enabled:
            return None
        key = (os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
        if key:
            base = (os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1").strip()
            model = (os.environ.get("LLM_MODEL") or "gpt-4o-mini").strip()
            return cls(key, base_url=base, model=model)
        xai_key = (os.environ.get("XAI_API_KEY") or os.environ.get("XAI_EVAL_KEY") or "").strip()
        if xai_key:
            base = (os.environ.get("XAI_BASE_URL") or "https://api.x.ai/v1").strip()
            model = (os.environ.get("LLM_MODEL") or os.environ.get("XAI_MODEL") or XAI_DEFAULT_MODEL).strip()
            return cls(xai_key, base_url=base, model=model, provider="xai")
        return None

    def _record_usage(self, data: Dict[str, Any]) -> None:
        usage = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(usage, dict):
            return
        for field in ("prompt_tokens", "completion_tokens"):
            try:
                self.usage[field] += int(usage.get(field) or 0)
            except (TypeError, ValueError):
                pass
        details = usage.get("prompt_tokens_details")
        if isinstance(details, dict):
            try:
                self.usage["cached_tokens"] += int(details.get("cached_tokens") or 0)
            except (TypeError, ValueError):
                pass
        ticks = usage.get("cost_in_usd_ticks")
        if isinstance(ticks, (int, float)):
            # xAI reports cost in ticks of 1e-10 USD.
            self.usage["cost_usd"] += float(ticks) / 1e10
            self.usage["cost_reported"] = True

    def _complete(self, messages: List[Dict[str, str]], max_tokens: int = 1400) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        endpoint = self.base_url + "/chat/completions"
        try:
            response = self.session.post(endpoint, json=payload, headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise LLMError("LLM request timed out.") from exc
        except requests.RequestException as exc:
            raise LLMError(f"LLM request failed ({type(exc).__name__}).") from exc
        self.usage["calls"] += 1
        if response.status_code >= 400:
            self.usage["failed_calls"] += 1
            raise LLMError(f"LLM request failed (HTTP {response.status_code}).")
        try:
            data = response.json()
            self._record_usage(data)
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM returned an unexpected response.") from exc
        if not isinstance(content, str):
            raise LLMError("LLM returned no text content.")
        return content

    def extract_claims(self, text: str, max_claims: int = 25) -> List[str]:
        system = (
            "You extract atomic, checkable factual claims from lesson text. "
            "Return ONLY a JSON array of strings, with no commentary."
        )
        user = (
            "Extract at most {limit} atomic factual claims from the lesson below. "
            "Split compound sentences into separate claims. Make each claim self-contained. "
            "Skip questions, instructions to students, opinions and pure headings. "
            "Skip user-interface text such as button labels, slider names, navigation, download links and loading messages. "
            "Keep each claim's original wording where possible, including popular myths stated as facts. "
            "Include every factual statement even if you believe it is wrong, a myth or disputed; "
            "do not filter claims by whether they are true. "
            "Keep numbers and units exactly as stated. If there are no claims, return [].\n\n"
            "LESSON:\n{text}"
        ).format(limit=int(max_claims), text=text[:60000])
        content = self._complete(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=1200,
        )
        parsed = _parse_json(content)
        if not isinstance(parsed, list):
            raise LLMError("Claim extraction did not return a JSON list.")
        claims: List[str] = []
        for item in parsed:
            if isinstance(item, str) and item.strip():
                claims.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("claim"), str) and item["claim"].strip():
                claims.append(item["claim"].strip())
            else:
                raise LLMError("Claim extraction returned an invalid list item.")
        return claims[:max_claims]

    def grade_sources(self, claim: str, sources: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        compact = []
        for index, source in enumerate(sources):
            highlights = source.get("highlights") or []
            compact.append(
                {
                    "index": index,
                    "title": _trim(source.get("title"), 180),
                    "domain": source.get("domain"),
                    "date": _trim(source.get("publishedDate"), 32),
                    "highlights": _trim(" ".join(str(h) for h in highlights) or str(source.get("text") or ""), 900),
                }
            )
        system = (
            "You are a careful evidence classifier. You never decide that a claim is false; "
            "you only describe how each source relates to the claim. Return strict JSON."
        )
        user = (
            "For EVERY source, decide how that source's own content relates to the CLAIM. "
            "Allowed stance values are exactly: supports, contradicts, qualifies, unrelated.\n"
            "- supports: the source states the claim, or reports findings consistent with it, without disputing it.\n"
            "- contradicts: the source disputes the claim, reports conflicting findings or a clearly different figure "
            "for the same quantity, or reports criticism, doubts or methodological problems with the claim or its study.\n"
            "- qualifies: the source is consistent with the claim but adds important caveats or limits "
            "(for example: only under certain conditions, preliminary, not peer reviewed, small sample, rough estimate).\n"
            "- unrelated: the source does not address the claim, is about a different topic that only shares words "
            "(for example a 'boil water' drinking-water notice versus the boiling point of water), is a different "
            "historical measurement that does not bear on the claim, or has too little text to tell.\n"
            "Judge by what the source says, not by which search found it or by words like 'however' or 'may' alone. "
            "Look at the source's overall position, including its title. If a source reports a study's finding but its "
            "main point is that experts dispute, doubt, question or debate that finding, or that the study is flawed, "
            "preliminary or not peer reviewed, label it contradicts (or qualifies if it only adds mild caveats). "
            "A source supports the claim only if it endorses or confirms the claim itself, not merely because it mentions it. "
            "Use only what is in the source's title and highlights; do not assume the source says something that is not there. "
            "For a well-established textbook fact, a source that discusses special exceptions or measurement conditions "
            "(for example superheating, altitude or pressure effects on boiling) qualifies the claim rather than contradicting it, "
            "unless it argues the stated value is wrong. Use supports (not qualifies) when a source states or confirms the claim and only adds routine context, such as how the value changes under other conditions (altitude, pressure) or gives the same value in other units or more precisely. Before labeling a source contradicts, check that it actually argues the claim is wrong; a paper that examines and rejects a challenge to the claim supports it. A fringe or non-mainstream paper disputing an established constant "
            "should be labeled contradicts only if it clearly argues against the claimed value. "
            "Never output any stance other than those four, and never call the claim false. "
            "For each source give a note of at most one short sentence explaining the stance. "
            "Return ONLY this JSON shape: "
            '{{"assessments":[{{"index":0,"stance":"supports","note":"..."}}]}} '
            "with exactly one assessment per source index.\n\n"
            "CLAIM: {claim}\n\nSOURCES: {sources}"
        ).format(claim=claim, sources=json.dumps(compact, ensure_ascii=False))
        content = self._complete(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max(1400, 90 * len(sources) + 200),
        )
        parsed = _parse_json(content)
        assessments = parsed.get("assessments") if isinstance(parsed, dict) else None
        if not isinstance(assessments, list):
            raise LLMError("Source grading did not return an assessments list.")
        allowed = {"supports", "contradicts", "qualifies", "unrelated"}
        by_index: Dict[int, Dict[str, str]] = {}
        for item in assessments:
            if not isinstance(item, dict):
                raise LLMError("Invalid assessment item.")
            try:
                index = int(item.get("index"))
            except (TypeError, ValueError) as exc:
                raise LLMError("Invalid assessment index.") from exc
            stance = str(item.get("stance") or "").strip().lower()
            if stance not in allowed or index in by_index:
                raise LLMError("Invalid or duplicate assessment.")
            by_index[index] = {"stance": stance, "note": _trim(item.get("note") or "", 260)}
        if len(by_index) != len(sources) or any(i not in by_index for i in range(len(sources))):
            raise LLMError("Assessments do not cover every source.")
        return [by_index[i] for i in range(len(sources))]


    def align_claims(self, original: List[str], edited: List[str]) -> List[Dict[str, Any]]:
        """Match claims from an original lesson to claims in an edited version.

        Returns a list of {"original": i or None, "edited": j or None,
        "change_types": [...], "note": "..."}. Every index appears exactly once.
        """
        system = (
            "You compare the factual claims in an original lesson with the claims in an edited version. "
            "You only describe differences; you never decide which version is right. Return strict JSON."
        )
        user = (
            "Match each ORIGINAL claim to the EDITED claim that states the same fact, if there is one. "
            "A match is allowed even when the wording, numbers, certainty or scope changed. "
            "Use one-to-one matching: each index appears at most once. "
            "An original claim with no match in the edited version was removed; an edited claim with no "
            "match in the original was added. Do not match claims about different facts just because they "
            "share words.\n"
            "For each matched pair, list change_types from: number, hedge, scope, causal, negation, wording. "
            "Use an empty list if the wording is the same. Give a short neutral note of what changed.\n"
            "Return ONLY this JSON shape: "
            '{{"matches":[{{"original":0,"edited":1,"change_types":[],"note":""}}],'
            '"removed":[2],"added":[0]}}\n\n'
            "ORIGINAL CLAIMS:\n{original}\n\nEDITED CLAIMS:\n{edited}"
        ).format(
            original=json.dumps({str(i): c for i, c in enumerate(original)}, ensure_ascii=False, indent=0),
            edited=json.dumps({str(j): c for j, c in enumerate(edited)}, ensure_ascii=False, indent=0),
        )
        content = self._complete(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max(1200, 60 * (len(original) + len(edited)) + 300),
        )
        parsed = _parse_json(content)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("matches"), list):
            raise LLMError("Claim alignment did not return a matches list.")
        pairs: List[Dict[str, Any]] = []
        seen_o, seen_e = set(), set()

        def _index(value: Any, size: int) -> int:
            if isinstance(value, bool):
                raise LLMError("Invalid alignment index.")
            try:
                index = int(value)
            except (TypeError, ValueError) as exc:
                raise LLMError("Invalid alignment index.") from exc
            if not 0 <= index < size:
                raise LLMError("Alignment index out of range.")
            return index

        for item in parsed["matches"]:
            if not isinstance(item, dict):
                raise LLMError("Invalid alignment match.")
            i = _index(item.get("original"), len(original))
            j = _index(item.get("edited"), len(edited))
            if i in seen_o or j in seen_e:
                raise LLMError("Duplicate alignment index.")
            seen_o.add(i)
            seen_e.add(j)
            types = item.get("change_types") if isinstance(item.get("change_types"), list) else []
            pairs.append({
                "original": i,
                "edited": j,
                "change_types": [str(t).strip().lower() for t in types],
                "note": _trim(item.get("note") or "", 240),
            })
        for i in range(len(original)):
            if i not in seen_o:
                pairs.append({"original": i, "edited": None})
        for j in range(len(edited)):
            if j not in seen_e:
                pairs.append({"original": None, "edited": j})
        return pairs
