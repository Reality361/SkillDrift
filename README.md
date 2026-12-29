# SkillDrift

**Detect stale agent instructions before they break a workflow.**

SkillDrift checks `SKILL.md` references against the current repository. It finds missing files, directories and Python symbols, validates supported script and dependency declarations, and uses Git changes to identify skills that may need review.

![SkillDrift terminal report showing five findings from the included example](docs/images/terminal.png)

## Quick start

From a checkout, run with Python 3.11 or newer. The scanner has zero runtime dependencies. Git is required for change-based scans.

```sh
python -m skilldrift
python -m skilldrift --root examples/drifted --skills skills/api/SKILL.example.md
```

The example intentionally returns exit code `1` with five findings. The first command scans the repository’s own maintenance skill and should exit `0`.

To install the CLI from this checkout, run `python -m pip install .` and use `skilldrift` in place of `python -m skilldrift`. Running from source needs no package installation.

```sh
python -m skilldrift --base origin/main
python -m skilldrift --skills .agents/skills --format json
```

| Flag | Behavior |
| --- | --- |
| `--root PATH` | Project root, defaulting to the current directory. |
| `--skills PATH` | Select a Markdown file or skill directory, relative to root. Repeat to select multiple paths. |
| `--base REF` | Select current skills touched by changes from the merge base of `REF` and `HEAD` to the working tree, including unignored untracked paths. Omit for a full scan. |
| `--format text\|json\|github` | Print a report, structured JSON, or inline GitHub annotations. |

By default, the scanner discovers files named `SKILL.md`. Default discovery uses Git’s tracked and unignored untracked files when available. Explicit directories are walked directly. Paths such as `.venv` and `node_modules` are excluded from directory discovery. Exit codes are `0` for a completed scan without findings, `1` for findings and `2` for a scan or usage error. A scan with zero eligible skills exits `0` and shows the count.

## What is checked

| Skill syntax | What SkillDrift checks |
| --- | --- |
| `src/api.py` or `docs/guides/` in inline code | Repository-relative path. A trailing slash asks for a directory. Inline `./` and `../` paths are relative to the skill. |
| `[API guide](../../docs/api.md)` | Markdown links and images relative to the skill file. Link fragments are ignored. |
| `src/api.py::Client.send` | Python functions, classes, methods and other static bindings in the referenced file. |
| `npm run test`, `pnpm test`, or `python scripts/check.py` | Named package scripts and supported interpreter script paths in inline code and labeled shell blocks. Script commands resolve from the root. |
| `node-dep:@example/sdk` | A direct dependency in the root `package.json`. |
| `python-dep:httpx` | A direct declaration in root `pyproject.toml`, `requirements.txt` or `requirements-dev.txt`. |

The Node package manager comes from `packageManager`, or from a single recognizable lockfile family. Findings include a source line and a proposed next step. Git-detected renames can supply the replacement path. The scanner reads the repository without applying suggestions, importing referenced Python modules, or running commands extracted from skills.

The first release uses static checks. Dynamic symbols, arbitrary shell pipelines, transitive or installed dependency versions, database contracts, and upstream behavior changes need separate validation. A diff scan uses the references it can extract from current skills. Full scans are useful for detecting existing drift and for repositories whose conventions are outside those rules.

## How it works

```mermaid
flowchart LR
    Skills["Agent skills<br/>SKILL.md"] --> Parse["Extract references"]
    Repo["Working tree<br/>Code and manifests"] --> Checks["Resolve paths, symbols,<br/>scripts and dependencies"]
    Git["Git changes<br/>Optional base revision"] --> Select["Select affected skills<br/>and map renames"]
    Parse --> Select
    Select --> Checks
    Checks --> Report["Line-level findings<br/>and repair suggestions"]
```

## GitHub Actions

[The included workflow](.github/workflows/ci.yml) scans this repository on pushes and pull requests. It uses the [composite action](action.yml), which can also scan another repository after SkillDrift is available to that repository.

Add the following to the consuming repository’s `.github/workflows/skill-drift.yml`. Replace `YOUR_HANDLE` and `REPLACE_WITH_COMMIT_SHA` with the published SkillDrift owner and full commit SHA.

```yaml
name: Skill drift

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: YOUR_HANDLE/SkillDrift@REPLACE_WITH_COMMIT_SHA
        with:
          base: ${{ github.event.pull_request.base.sha || '' }}
```

Pull requests scan affected skills. Pushes run a full scan. For monorepos or a specific skills directory, use the `skills` input to narrow discovery. Manifest checks still use the scan root.

## Development

```sh
python -m unittest discover -s tests -v
```
