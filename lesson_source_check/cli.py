"""Command-line interface for Lesson Source Check."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core import check_lesson
from .exa import ExaAuthError, ExaConfigError, ExaError
from .loader import LoaderError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lesson-source-check",
        description="Find independent evidence for factual claims in a lesson.",
    )
    parser.add_argument("input", help="Lesson file (.txt, .md, .markdown, .html, .htm) or http(s) URL")
    parser.add_argument("--out-dir", default=".", help="Directory for report files (default: current directory)")
    parser.add_argument("--name", default=None, help="Basename for report files (default: from input name)")
    parser.add_argument("--mock", default=None, metavar="PATH", help="Use a local Exa fixture instead of the live API")
    parser.add_argument("--deep", action="store_true", help="Add a fifth, deep Exa search for each claim")
    parser.add_argument("--searches-per-claim", type=int, default=4,
                        help="Number of automatic searches per claim: 3 or 4 (default: 4; --deep adds a fifth)")
    parser.add_argument("--num-results", type=int, default=8,
                        help="Results requested per search, 1-10 (default: 8)")
    parser.add_argument("--max-claims", type=int, default=25, help="Maximum claims to check (default: 25)")
    parser.add_argument("--no-llm", action="store_true", help="Disable the optional OpenAI-compatible LLM")
    parser.add_argument("--json-only", action="store_true", help="Write only the JSON report")
    parser.add_argument("--quiet", action="store_true", help="Print no summary")
    return parser


def _print_summary(result: dict) -> None:
    mode = result["mode"]
    print(f"Lesson Source Check v{__version__} - {result['input']['name']}")
    print(
        "Search: {exa} | extraction: {ext} | grading: {grade}".format(
            exa="mock fixture" if mode["exa"] == "mock" else "live Exa",
            ext=mode["extraction"],
            grade=mode["grading"],
        )
    )
    claims = result.get("claims", [])
    if not claims:
        print("No checkable claims found.")
    for index, claim in enumerate(claims, 1):
        text = " ".join(claim["claim"].split())
        if len(text) > 68:
            text = text[:65] + "..."
        counts = claim["counts"]
        independent = counts.get("supports", 0) + counts.get("contradicts", 0) + counts.get("qualifies", 0)
        print(f"{index:>2}. {text} -> {claim['grade']} ({independent} independent sources)")


def build_compare_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lesson-source-check compare",
        description=(
            "Compare an original lesson with an edited version and report claims that were "
            "kept, changed, removed or added."
        ),
    )
    parser.add_argument("original", help="Original lesson file or http(s) URL")
    parser.add_argument("edited", help="Edited lesson file or http(s) URL")
    parser.add_argument("--check-sources", action="store_true",
                        help="Grade changed and added claims with the multi-source Exa check")
    parser.add_argument("--out-dir", default=".", help="Directory for report files (default: current directory)")
    parser.add_argument("--name", default=None,
                        help="Basename for report files (default: ORIGINAL-vs-EDITED; '.compare' is appended)")
    parser.add_argument("--mock", default=None, metavar="PATH",
                        help="Use a local Exa fixture instead of the live API (with --check-sources)")
    parser.add_argument("--deep", action="store_true", help="Add a fifth, deep Exa search for each checked claim")
    parser.add_argument("--searches-per-claim", type=int, default=4,
                        help="Number of automatic searches per checked claim: 3 or 4 (default: 4)")
    parser.add_argument("--num-results", type=int, default=8,
                        help="Results requested per search, 1-10 (default: 8)")
    parser.add_argument("--max-claims", type=int, default=40,
                        help="Maximum claims to extract from each version (default: 40)")
    parser.add_argument("--no-llm", action="store_true",
                        help="Disable the optional LLM; use heuristic extraction and text-similarity alignment")
    parser.add_argument("--json-only", action="store_true", help="Write only the JSON report")
    parser.add_argument("--quiet", action="store_true", help="Print no summary")
    return parser


def _short(text, limit=60):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _print_compare_summary(result: dict) -> None:
    mode = result["mode"]
    print(f"Lesson Source Check v{__version__} - before-and-after comparison")
    print(f"Original: {result['original']['value']}")
    print(f"Edited:   {result['edited']['value']}")
    search = {"not used": "not used", "mock": "mock fixture"}.get(mode["exa"], "live Exa")
    print(
        "Extraction: {ext} | alignment: {align} | source check: {search}".format(
            ext=mode["extraction"], align=mode["alignment"], search=search
        )
    )
    summary = result["summary"]
    print(", ".join(f"{status} {summary.get(status, 0)}" for status in ("kept", "changed", "removed", "added")))
    for index, entry in enumerate(result.get("entries", []), 1):
        status = entry["status"]
        if status == "kept":
            line = _short(entry["original"], 90)
        elif status == "removed":
            line = _short(entry["original"], 90)
        elif status == "added":
            line = _short(entry["edited"], 90)
        else:
            line = f"{_short(entry['original'], 50)}  ->  {_short(entry['edited'], 50)} ({entry['change']})"
        grade = ""
        if entry.get("source_check"):
            grade = f" [sources: {entry['source_check']['grade']}]"
        print(f"{index:>2}. {status:<8} {line}{grade}")


def compare_main(argv) -> int:
    from .compare import compare_lessons

    parser = build_compare_parser()
    args = parser.parse_args(argv)
    if not 3 <= args.searches_per_claim <= 4:
        parser.error("--searches-per-claim must be 3 or 4 (use --deep to add a fifth deep search)")
    if not 1 <= args.num_results <= 10:
        parser.error("--num-results must be between 1 and 10")
    if args.max_claims < 1:
        parser.error("--max-claims must be at least 1")
    try:
        result = compare_lessons(
            args.original,
            args.edited,
            out_dir=args.out_dir,
            name=args.name,
            check_sources=args.check_sources,
            mock=args.mock,
            deep=args.deep,
            searches_per_claim=args.searches_per_claim,
            num_results=args.num_results,
            max_claims=args.max_claims,
            use_llm=not args.no_llm,
            json_only=args.json_only,
        )
    except (ExaConfigError, ExaAuthError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (ExaError, LoaderError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not args.quiet:
        _print_compare_summary(result)
        base = Path(args.out_dir)
        basename = result["output_basename"]
        if not args.json_only:
            print(f"Markdown: {base / (basename + '.report.md')}")
        print(f"JSON: {base / (basename + '.report.json')}")
    return 0


def main(argv=None) -> int:
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if argv_list and argv_list[0] == "compare":
        return compare_main(argv_list[1:])
    parser = build_parser()
    args = parser.parse_args(argv)

    if not 3 <= args.searches_per_claim <= 4:
        parser.error("--searches-per-claim must be 3 or 4 (use --deep to add a fifth deep search)")
    if not 1 <= args.num_results <= 10:
        parser.error("--num-results must be between 1 and 10")
    if args.max_claims < 1:
        parser.error("--max-claims must be at least 1")

    try:
        result = check_lesson(
            args.input,
            out_dir=args.out_dir,
            name=args.name,
            mock=args.mock,
            deep=args.deep,
            searches_per_claim=args.searches_per_claim,
            num_results=args.num_results,
            max_claims=args.max_claims,
            use_llm=not args.no_llm,
            json_only=args.json_only,
            quiet=args.quiet,
        )
    except ExaConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except ExaAuthError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (ExaError, LoaderError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not args.quiet:
        _print_summary(result)
        base = Path(args.out_dir)
        basename = result["output_basename"]
        if not args.json_only:
            print(f"Markdown: {base / (basename + '.report.md')}")
        print(f"JSON: {base / (basename + '.report.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
