"""Command-line interface for SkillDrift."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .checks import Report, scan
from .repository import ScanError, git_changes


def escape_command(value: str, *, property_value: bool = False) -> str:
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if property_value else value


def output(report: Report, format_name: str, *, diff: bool) -> None:
    if format_name == "json":
        print(json.dumps(asdict(report), ensure_ascii=True, indent=2))
        return
    if format_name == "text":
        print("SkillDrift | skill drift report")
        for impact in report.affected_skills:
            paths = ", ".join(impact.paths)
            print(f"  Affected: {impact.skill} ({paths})")
        if diff and not report.affected_skills:
            print("  No current skills matched the Git changes.")
    for finding in report.findings:
        if format_name == "github":
            file = escape_command(finding.skill, property_value=True)
            message = escape_command(f"{finding.message} {finding.suggestion}")
            print(f"::error file={file},line={finding.line},title={finding.code}::{message}")
        else:
            print(f"\n  {finding.skill}:{finding.line} [{finding.code}]")
            print(f"    {finding.message}")
            print(f"    Suggestion: {finding.suggestion}")
    count = len(report.findings)
    print(f"\nChecked {report.checked_skills} of {report.discovered_skills} skill(s); "
          f"{count} finding(s).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skilldrift", description="Find drift in repository-backed agent skills."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Repository or project directory")
    parser.add_argument("--skills", action="append", default=[], metavar="PATH",
                        help="Select a relative skill file or directory (repeatable)")
    parser.add_argument("--base", metavar="REF", help="Check skills affected since the Git merge base")
    parser.add_argument("--format", choices=("text", "json", "github"), default="text",
                        help="Output format (default: text)")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        if not root.is_dir():
            raise ScanError(f"Repository directory does not exist: {root}")
        changes = git_changes(root, args.base) if args.base is not None else None
        report = scan(root, args.skills, changes)
        output(report, args.format, diff=changes is not None)
    except (ScanError, OSError, UnicodeError, RuntimeError) as exc:
        print(f"skilldrift: {exc}", file=sys.stderr)
        return 2
    return 1 if report.findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
