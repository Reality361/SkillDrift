"""Path discovery and Git change collection."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".nox",
                ".pytest_cache", ".mypy_cache", ".ruff_cache", "build", "dist"}


class ScanError(Exception):
    """The requested scan could not be completed."""


def local_path(root: Path, start: Path, target: str) -> str | None:
    """Normalize a repository-relative path without reading external targets."""
    if not target or target.startswith(("/", "\\")) or ":" in target or "\0" in target:
        return None
    candidate = Path(os.path.abspath(start / target))
    try:
        logical = candidate.relative_to(root)
        physical = candidate.resolve().relative_to(root)
    except (ValueError, RuntimeError, OSError):
        return None
    if any(path.parts and path.parts[0].casefold() == ".git" for path in (logical, physical)):
        return None
    return logical.as_posix()


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanError(f"Git could not run: {exc}") from exc
    if check and proc.returncode:
        message = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ScanError(message or f"Git command failed: git {args[0]}")
    return proc


def fields(data: bytes) -> list[str]:
    return [os.fsdecode(item) for item in data.split(b"\0") if item]


def is_git(root: Path) -> bool:
    return bool(shutil.which("git")) and git(
        root, "rev-parse", "--is-inside-work-tree", check=False
    ).stdout.strip() == b"true"


@dataclass
class Changes:
    paths: set[str] = field(default_factory=set)
    renames: dict[str, str] = field(default_factory=dict)

    def matching(self, paths: list[str]) -> set[str]:
        matches = set()
        for path in paths:
            if path == ".":
                matches.update(self.paths)
            elif path in self.paths:
                matches.add(path)
            else:
                matches.update(item for item in self.paths if item.startswith(path + "/"))
        return matches


def git_changes(root: Path, base: str) -> Changes:
    if not is_git(root):
        raise ScanError("--base requires Git and a repository with commits.")
    if not base or base.startswith("-"):
        raise ScanError("--base must be a Git revision.")
    revision = git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}")
    head = git(root, "merge-base", revision.stdout.decode("ascii").strip(), "HEAD")
    merge_base = head.stdout.decode("ascii").strip()
    status = git(root, "diff", "--no-ext-diff", "--no-textconv", "--relative",
                 "-M", "--name-status", "-z", merge_base, "--", ".")
    changes = Changes()
    entries = iter(fields(status.stdout))
    for change in entries:
        old = next(entries)
        changes.paths.add(old)
        if change.startswith(("R", "C")):
            new = next(entries)
            changes.paths.add(new)
            if change.startswith("R"):
                changes.renames[old] = new
    changes.paths.update(fields(git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout))
    return changes


def discover(root: Path, selections: list[str]) -> list[str]:
    if not selections and is_git(root):
        candidates = fields(git(root, "ls-files", "--cached", "--others",
                                "--exclude-standard", "-z").stdout)
        return sorted({path for path in candidates
                       if Path(path).name == "SKILL.md"
                       and not (set(Path(path).parts) & IGNORED_DIRS)
                       and local_path(root, root, path) is not None
                       and (root / path).is_file()})

    found = set()
    for selection in selections or ["."]:
        if re.match(r"^[A-Za-z]:", selection) or Path(selection).is_absolute():
            raise ScanError(f"--skills expects a path relative to --root: {selection}")
        name = local_path(root, root, selection)
        if name is None or not (root / name).exists():
            raise ScanError(f"Skill path is missing or outside the repository: {selection}")
        path = root / name
        if path.is_file():
            if path.suffix.lower() != ".md":
                raise ScanError(f"Expected a Markdown file: {selection}")
            found.add(name)
            continue
        for directory, folders, files in os.walk(path):
            parent = Path(directory)
            folders[:] = [folder for folder in folders
                          if folder not in IGNORED_DIRS
                          and (parent / folder).resolve() == parent / folder]
            if "SKILL.md" in files:
                candidate = parent / "SKILL.md"
                if not candidate.is_symlink() and candidate.is_file():
                    found.add(candidate.relative_to(root).as_posix())
    return sorted(found)
