"""Resolve references against the current repository without running their commands."""
from __future__ import annotations

import ast
import json
import re
import tokenize
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .references import Reference, references
from .repository import Changes, ScanError, discover, local_path

LOCKS = {
    "npm": ("package-lock.json", "npm-shrinkwrap.json"),
    "pnpm": ("pnpm-lock.yaml",),
    "yarn": ("yarn.lock",),
    "bun": ("bun.lock", "bun.lockb"),
}
NODE_METADATA = ("package.json", *(path for paths in LOCKS.values() for path in paths))
PYTHON_METADATA = ("pyproject.toml", "requirements.txt", "requirements-dev.txt")
NODE_DEPENDENCY_GROUPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
PACKAGE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class Finding:
    skill: str
    line: int
    code: str
    message: str
    suggestion: str
    path: str | None = None


@dataclass(frozen=True)
class Impact:
    skill: str
    paths: list[str]


@dataclass(frozen=True)
class Report:
    discovered_skills: int
    checked_skills: int
    findings: list[Finding]
    affected_skills: list[Impact]


def python_names(body: list[ast.stmt]) -> set[str]:
    names = set()
    for node in body:
        if isinstance(node, ast.ClassDef):
            names.add(node.name)
            names.update(f"{node.name}.{name}" for name in python_names(node.body))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(target.id for target in targets if isinstance(target, ast.Name))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(alias.asname or alias.name.split(".")[0] for alias in node.names
                         if alias.name != "*")
    return names


def normalize_package(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class Repository:
    def __init__(self, root: Path):
        self.root = root.resolve()
        # Cache only for this scan, so later scans see any edits.
        self.package = cache(self.read_package)
        self.python_dependencies = cache(self.read_python_dependencies)
        self.symbols = cache(self.read_symbols)

    def file(self, name: str) -> Path | None:
        path = self.root / name
        return path if local_path(self.root, self.root, name) is not None and path.is_file() else None

    def read_package(self) -> dict:
        path = self.file("package.json")
        if path is None:
            return {}
        try:
            package = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(package, dict):
                raise ValueError("expected an object")
            for key in ("scripts", *NODE_DEPENDENCY_GROUPS):
                if key in package and not isinstance(package[key], dict):
                    raise ValueError(f"expected an object for {key}")
        except (ValueError, OSError) as exc:
            raise ScanError(f"Could not read package.json: {exc}") from exc
        return package

    def manager(self, package: dict) -> str | None:
        declared = package.get("packageManager")
        if isinstance(declared, str):
            explicit = declared.partition("@")[0]
            if explicit in LOCKS:
                return explicit
        detected = [manager for manager, names in LOCKS.items()
                    if any(self.file(name) for name in names)]
        return detected[0] if len(detected) == 1 else None

    def read_python_dependencies(self) -> set[str]:
        specs = []
        try:
            for name in PYTHON_METADATA:
                path = self.file(name)
                if path is None:
                    continue
                if name == "pyproject.toml":
                    config = tomllib.loads(path.read_text(encoding="utf-8-sig"))
                    project = config.get("project", {})
                    specs.extend(project.get("dependencies", []))
                    for group in project.get("optional-dependencies", {}).values():
                        specs.extend(group)
                    for group in config.get("dependency-groups", {}).values():
                        specs.extend(spec for spec in group if isinstance(spec, str))
                else:
                    specs.extend(path.read_text(encoding="utf-8-sig").splitlines())
        except (ValueError, OSError, TypeError, AttributeError) as exc:
            raise ScanError(f"Could not read Python dependency declarations: {exc}") from exc
        names = set()
        for spec in specs:
            if not isinstance(spec, str):
                continue
            spec = spec.strip()
            if not spec or "://" in spec.split(maxsplit=1)[0]:
                continue
            if match := PACKAGE_NAME.match(spec):
                if not spec[match.end():].startswith(("/", "\\")):
                    names.add(normalize_package(match.group()))
        return names

    def read_symbols(self, name: str) -> set[str]:
        path = self.file(name)
        if path is None:
            return set()
        try:
            with tokenize.open(path) as source:
                return python_names(ast.parse(source.read(), filename=name).body)
        except (OSError, ValueError, SyntaxError) as exc:
            raise ScanError(f"Could not parse {name}: {exc}") from exc

    def target(self, skill: str, ref: Reference) -> str | None:
        start = (self.root / skill).parent if ref.relative_to_skill else self.root
        return local_path(self.root, start, ref.target)

    def reference_paths(self, skill: str, ref: Reference) -> list[str]:
        if ref.kind == "script":
            return list(NODE_METADATA)
        if ref.kind == "dependency":
            return ["package.json"] if ref.detail == "node" else list(PYTHON_METADATA)
        target = self.target(skill, ref)
        return [target] if target is not None else []

    def check(self, skill: str, ref: Reference, changes: Changes | None) -> list[Finding]:
        if ref.kind == "script":
            return self.check_script(skill, ref)
        if ref.kind == "dependency":
            return self.check_dependency(skill, ref)
        target = self.target(skill, ref)
        if target is None:
            return [Finding(skill, ref.line, "OUTSIDE_REPOSITORY",
                            f"Reference leaves the repository or uses an absolute path: {ref.target}.",
                            "Use a repository-relative path.")]
        path = self.root / target
        exists = path.exists()
        if ref.kind in {"file", "symbol"}:
            exists = path.is_file()
        elif ref.target.endswith("/"):
            exists = path.is_dir()
        if not exists:
            suggestion = "Update the reference to an existing repository path."
            if changes and target in changes.renames:
                new = changes.renames[target]
                if self.file(new):
                    suggestion = f"Git detected a rename to {new}. Review and update the reference."
            return [Finding(skill, ref.line, "MISSING_PATH", f"Path not found: {target}.",
                            suggestion, target)]
        if ref.kind == "symbol" and ref.detail not in self.symbols(target):
            return [Finding(skill, ref.line, "MISSING_SYMBOL",
                            f"Python symbol {ref.detail} not found in {target}.",
                            "Review the current API and update the symbol reference.", target)]
        return []

    def check_script(self, skill: str, ref: Reference) -> list[Finding]:
        package = self.package()
        findings = []
        manager = self.manager(package)
        if manager and ref.detail != manager:
            findings.append(Finding(
                skill, ref.line, "PACKAGE_MANAGER",
                f"Skill uses {ref.detail}, but the repository selects {manager}.",
                f"Use {manager} run {ref.target}.", "package.json",
            ))
        if not isinstance(package.get("scripts", {}).get(ref.target), str):
            findings.append(Finding(
                skill, ref.line, "MISSING_SCRIPT",
                f"Script {ref.target} is not declared in root package.json.",
                "Use an existing script or declare the intended script.", "package.json",
            ))
        return findings

    def check_dependency(self, skill: str, ref: Reference) -> list[Finding]:
        if ref.detail == "python":
            declared = normalize_package(ref.target) in self.python_dependencies()
            source = "Python dependency files"
        else:
            package = self.package()
            declared = any(ref.target in package.get(group, {}) for group in NODE_DEPENDENCY_GROUPS)
            source = "package.json"
        if declared:
            return []
        return [Finding(skill, ref.line, "MISSING_DEPENDENCY",
                        f"Dependency {ref.target} is not declared in {source}.",
                        "Check the current dependency name and update the skill or manifest.")]


def scan(root: Path, selections: list[str], changes: Changes | None = None) -> Report:
    repo = Repository(root)
    skills = discover(repo.root, selections)
    findings = []
    impacts = []
    checked = 0
    for skill in skills:
        try:
            text = (repo.root / skill).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise ScanError(f"Could not read {skill}: {exc}") from exc
        refs = references(text)
        if changes is not None:
            paths = [skill, *(path for ref in refs for path in repo.reference_paths(skill, ref))]
            matched = changes.matching(paths)
            if not matched:
                continue
            impacts.append(Impact(skill, sorted(matched)))
        checked += 1
        for ref in refs:
            findings.extend(repo.check(skill, ref, changes))
    return Report(len(skills), checked, list(dict.fromkeys(findings)), impacts)
