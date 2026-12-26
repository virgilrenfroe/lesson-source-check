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


def main(argv=None) -> int:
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
