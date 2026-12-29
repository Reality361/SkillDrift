"""Extract supported repository references from Markdown."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote

INLINE = re.compile(r"(?<!\x60)(\x60+)(?!\x60)(.*?)(?<!\x60)\1(?!\x60)")
LINK = re.compile(r"!?\[[^\]\n]*\]\((?:<([^>\n]+)>|((?:\\[()]|[^\s()])+))(?:\s+['\"][^'\"]*['\"])?\s*\)")
FENCE = re.compile(r"^\s*(\x60{3,}|~{3,})\s*(.*)$")
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
SHELLS = {"bash", "sh", "shell", "zsh", "fish", "powershell", "pwsh", "ps1", "cmd", "bat"}
DEPENDENCY = re.compile(r"(node|python)-dep:([@A-Za-z0-9][A-Za-z0-9_./@-]*)$")
SYMBOL = re.compile(r"(.+\.py)::((?:[^\W\d]\w*\.)*[^\W\d]\w*)$")
MANAGERS = r"npm|pnpm|yarn|bun"
SCRIPT = re.compile(rf"({MANAGERS})\s+run\s+([\w:.-]+)(?:\s|$)")
DIRECT_SCRIPT = re.compile(rf"({MANAGERS})\s+(test|start|stop|restart)(?:\s|$)")
INTERPRETER = re.compile(r"(?:python(?:3(?:\.\d+)?)?|py|node|bash|sh|pwsh|powershell)(?:\.exe)?\s+(?:(?:-NoProfile|-File)\s+)*(?:\"([^\"]+)\"|'([^']+)'|([^\s;&|<>]+))", re.IGNORECASE)
FILE_NAME = re.compile(r"[\w .@+(){}\[\]$&-]+\.[\w+-]{1,16}$")
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


@dataclass(frozen=True)
class Reference:
    line: int
    kind: str
    target: str
    detail: str = ""
    relative_to_skill: bool = False


def looks_like_path(value: str) -> bool:
    return (
        bool(value)
        and not value.startswith(("$", "<", "//", "#"))
        and not SCHEME.match(value)
        and "*" not in value
        and "?" not in value
        and (" " not in value or "/" in value or "\\" in value)
        and (
            "/" in value or "\\" in value or bool(FILE_NAME.fullmatch(value))
            or value in {"Makefile", "Dockerfile", "LICENSE", "Procfile", "README"}
        )
    )


def command(line: int, value: str) -> Reference | None:
    value = re.sub(r"^(?:[$%>]\s+|PS>\s+)", "", value.strip())
    script = SCRIPT.match(value) or DIRECT_SCRIPT.match(value)
    if script:
        manager, name = script.groups()
        return Reference(line, "script", name, manager)
    match = INTERPRETER.match(value)
    if match:
        target = next(part for part in match.groups() if part is not None)
        if not target.startswith("-") and looks_like_path(target):
            return Reference(line, "file", target.replace("\\", "/"))
    return None


def inline(line: int, value: str) -> Reference | None:
    value = value.strip()
    dependency = DEPENDENCY.fullmatch(value)
    if dependency:
        ecosystem, name = dependency.groups()
        return Reference(line, "dependency", name, ecosystem)
    if parsed := command(line, value):
        return parsed
    if symbol := SYMBOL.fullmatch(value):
        path, name = symbol.groups()
        if looks_like_path(path):
            return Reference(line, "symbol", path.replace("\\", "/"), name)
    if looks_like_path(value):
        path = value.replace("\\", "/")
        return Reference(line, "path", path, relative_to_skill=path.startswith(("./", "../")))
    return None


def references(markdown: str) -> list[Reference]:
    # Replace comments with spaces while preserving source positions.
    markdown = COMMENT.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), markdown)
    lines = markdown.splitlines()
    first = 0
    if lines and lines[0].strip() == "---":
        first = next((i + 1 for i, line in enumerate(lines[1:], 1)
                      if line.strip() in {"---", "..."}), 0)

    found = []
    fence = ""
    shell_fence = False
    for number, line in enumerate(lines[first:], first + 1):
        if match := FENCE.match(line):
            marker, info = match.groups()
            if not fence:
                fence = marker
                shell_fence = bool(info.split()) and info.split()[0].lower() in SHELLS
                continue
            if marker[0] == fence[0] and len(marker) >= len(fence) and not info.strip():
                fence = ""
                continue
        if fence:
            if shell_fence and (parsed := command(number, line)):
                found.append(parsed)
            continue
        if line.startswith(("    ", "\t")) and not line.lstrip().startswith(("-", "*", "+")):
            continue

        spans = list(INLINE.finditer(line))
        for match in spans:
            if parsed := inline(number, match.group(2)):
                found.append(parsed)

        prose = line
        for match in reversed(spans):
            prose = prose[:match.start()] + " " * (match.end() - match.start()) + prose[match.end():]
        for match in LINK.finditer(prose):
            target = match.group(1) or match.group(2)
            if target.startswith(("/", "#")) or SCHEME.match(target):
                continue
            path = unquote(target.split("#", 1)[0].split("?", 1)[0])
            path = path.replace(r"\(", "(").replace(r"\)", ")")
            if path:
                found.append(Reference(number, "path", path.replace("\\", "/"), relative_to_skill=True))
    return list(dict.fromkeys(found))
