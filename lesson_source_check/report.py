"""Markdown and JSON report writers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from . import __version__
from .grading import ALLOWED_STANCES, GRADES

CAVEAT = (
    "Grades describe only what these searches found. A grade of \"not found\" means no "
    "relevant supporting source was found by the searches; it does not mean the claim is "
    "false. No grade in this report is a verdict of falsehood."
)


def _method_label(value: str) -> str:
    if value == "llm":
        return "LLM"
    if value == "mixed":
        return "LLM with heuristic fallback"
    return "heuristic rules"


def _md_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def _date_only(value: Any) -> str:
    text = str(value or "").strip()
    return text[:10] if text else "n/a"


def render_markdown(result: Dict[str, Any]) -> str:
    mode = result["mode"]
    search_mode = "Mock fixture (offline)" if mode["exa"] == "mock" else "Live Exa search"
    lines: List[str] = []
    lines.append(f"# Lesson Source Check: {result['input']['name']}")
    lines.append("")
    lines.append(f"- **Input:** {result['input']['value']}")
    lines.append(f"- **Generated:** {result['generated_at']}")
    lines.append(f"- **Version:** {result['version']}")
    lines.append(f"- **Search mode:** {search_mode}")
    lines.append(f"- **Claim extraction:** {_method_label(mode['extraction'])}")
    lines.append(f"- **Evidence grading:** {_method_label(mode['grading'])}")
    llm = result.get("llm")
    if isinstance(llm, dict) and llm.get("model"):
        cost = llm.get("cost_usd")
        cost_text = f", about ${float(cost):.4f}" if llm.get("cost_reported") and cost is not None else ""
        lines.append(
            f"- **LLM:** {llm.get('model')} ({llm.get('provider')}), {llm.get('calls', 0)} call(s), "
            f"{llm.get('prompt_tokens', 0)} input + {llm.get('completion_tokens', 0)} output tokens{cost_text}"
        )
    lines.append(f"- **Searches run:** {result.get('searches_run', 0)}")
    lines.append("")

    lines.append("## Summary")
    lines.append("")
    lines.append("| Grade | Claims |")
    lines.append("| --- | ---: |")
    for grade in GRADES:
        lines.append(f"| {grade} | {result['summary'].get(grade, 0)} |")
    lines.append("")

    lines.append("## Claims")
    lines.append("")
    claims = result.get("claims") or []
    if not claims:
        lines.append("No checkable claims were found in this lesson.")
        lines.append("")
    for index, claim in enumerate(claims, 1):
        counts = claim.get("counts") or {}
        lines.append(f"### {index}. {claim['claim']}")
        lines.append("")
        lines.append(f"**Grade:** {claim['grade']}")
        lines.append("")
        lines.append(f"**Note:** {claim['note']}")
        lines.append("")
        lines.append(
            "**Independent domains by stance:** "
            + ", ".join(f"{stance} {counts.get(stance, 0)}" for stance in ALLOWED_STANCES)
        )
        lines.append("")
        sources = claim.get("sources") or []
        if not sources:
            lines.append("No relevant sources were kept for this claim.")
            lines.append("")
            continue
        lines.append("| Source | Domain | Published | Stance | Found by |")
        lines.append("| --- | --- | --- | --- | --- |")
        for source in sources:
            title = _md_cell(source.get("title") or source.get("url"))
            url = str(source.get("url") or "")
            lines.append(
                "| [{title}]({url}) | {domain} | {date} | {stance} | {found_by} |".format(
                    title=title,
                    url=url,
                    domain=_md_cell(source.get("domain")),
                    date=_date_only(source.get("publishedDate")),
                    stance=_md_cell(source.get("stance")),
                    found_by=_md_cell(source.get("found_by")),
                )
            )
        lines.append("")

    lines.append("## Caveat")
    lines.append("")
    lines.append(CAVEAT)
    lines.append("")
    cost = result.get("exa_cost_usd", 0.0)
    if mode["exa"] == "mock":
        lines.append(f"**Exa cost reported:** ${cost:.4f} (mock fixture, no live API calls)")
    else:
        lines.append(f"**Exa cost reported:** ${cost:.4f} (sum of costDollars.total)")
    lines.append("")
    return "\n".join(lines)


def write_reports(
    result: Dict[str, Any],
    out_dir: str,
    basename: str,
    json_only: bool = False,
) -> Dict[str, str]:
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}

    json_path = out / f"{basename}.report.json"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    paths["json"] = str(json_path)

    if not json_only:
        md_path = out / f"{basename}.report.md"
        md_path.write_text(render_markdown(result), encoding="utf-8")
        paths["markdown"] = str(md_path)
    return paths
