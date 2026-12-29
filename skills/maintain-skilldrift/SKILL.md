---
name: maintain-skilldrift
description: Check a SkillDrift change before opening a pull request.
---

# Maintain SkillDrift

Update the reference parser in `skilldrift/references.py` and the checks in
`skilldrift/checks.py`. Keep the CLI entry point `skilldrift/__main__.py::main`
available. Read the [usage guide](../../README.md) when changing scan behavior.

Run the following from the repository root.

```shell
python -m unittest discover -s tests -v
python -m skilldrift
```
