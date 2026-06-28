#!/usr/bin/env python3
"""
Cerberus CLI -- review Python files directly from your terminal.

Usage:
  python -m cli.review path/to/file.py
  cat myfile.py | python -m cli.review --stdin
  python -m cli.review path/to/file.py --context "This is a Django view"
"""

import argparse
import asyncio
import sys
from pathlib import Path

from core.orchestrator import ReviewOrchestrator
from schemas.models import ReviewRequest


SEVERITY_COLOR = {
    "critical": "\033[91m",
    "high":     "\033[33m",
    "medium":   "\033[93m",
    "low":      "\033[94m",
    "info":     "\033[96m",
}
RESET = "\033[0m"
BOLD  = "\033[1m"


def color(text: str, severity: str) -> str:
    return f"{SEVERITY_COLOR.get(severity, '')}{text}{RESET}"


def print_result(result, use_color: bool = True):
    print(f"\n{BOLD}Cerberus Review: {result.filename}{RESET}")
    print(f"Review ID : {result.review_id}")
    print(f"Findings  : {result.total_findings} ({result.critical_count} critical, {result.high_count} high)")
    print(f"Latency   : {result.total_latency_ms:.0f}ms | Tokens: {result.total_tokens}")
    print()

    for agent_result in result.agent_results:
        agent_label = f"-- {agent_result.agent_name.upper()} AGENT ({len(agent_result.findings)} findings) --"
        print(f"{BOLD}{agent_label}{RESET}")

        if not agent_result.findings:
            print("  No findings.\n")
            continue

        for f in agent_result.findings:
            sev = f.severity.value
            loc = f" line {f.line_start}" if f.line_start else ""
            label = color(f"[{sev.upper()}]", sev) if use_color else f"[{sev.upper()}]"
            print(f"  {label}{loc}: {f.message}")
            if f.suggestion:
                print(f"    Suggestion: {f.suggestion}")

        print(f"\n  Summary: {agent_result.summary}\n")

    print(f"{BOLD}Overall:{RESET} {result.overall_summary}")
    print()


async def run_review(code: str, filename: str, context: str = ""):
    orchestrator = ReviewOrchestrator()
    req = ReviewRequest(code=code, filename=filename, context=context or None)
    return await orchestrator.review(req, trigger="cli")


def main():
    parser = argparse.ArgumentParser(
        description="Cerberus -- AI code review agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("filepath", nargs="?", help="Path to Python file")
    parser.add_argument("--stdin", action="store_true", help="Read code from stdin")
    parser.add_argument("--context", default="", help="Optional context about the code")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output raw JSON")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    args = parser.parse_args()

    if args.stdin or (not sys.stdin.isatty() and not args.filepath):
        code = sys.stdin.read()
        filename = "stdin.py"
    elif args.filepath:
        path = Path(args.filepath)
        if not path.exists():
            print(f"Error: file not found: {args.filepath}", file=sys.stderr)
            sys.exit(1)
        if path.suffix != ".py":
            print(f"Warning: {args.filepath} is not a .py file -- reviewing anyway")
        code = path.read_text()
        filename = path.name
    else:
        parser.print_help()
        sys.exit(1)

    if not code.strip():
        print("Error: no code to review", file=sys.stderr)
        sys.exit(1)

    result = asyncio.run(run_review(code, filename, args.context))

    if args.as_json:
        print(result.model_dump_json(indent=2))
    else:
        print_result(result, use_color=not args.no_color)

    if result.critical_count > 0:
        sys.exit(2)


if __name__ == "__main__":
    main()
