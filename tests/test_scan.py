import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from skilldrift.checks import scan
from skilldrift.repository import git_changes


class ScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="SkillDrift test ")
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.root = self.parent / "repo 中文 & tools"
        self.root.mkdir()

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def cli(self, *args):
        source = Path(__file__).resolve().parents[1]
        return subprocess.run([sys.executable, "-B", "-m", "skilldrift", "--root",
                               str(self.root), *args], cwd=source, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=20)

    def test_file_directory_and_links_with_special_characters(self):
        self.write("skills/api/SKILL.md", "Use `src/中文 & tools/` and "
                   "[guide](<../../docs/入门 指南.md#start>).\n")
        self.write("src/中文 & tools/runner.py", "print('ready')\n")
        self.write("docs/入门 指南.md", "# Start\n")
        self.assertEqual(scan(self.root, []).findings, [])
        (self.root / "docs/入门 指南.md").unlink()
        report = scan(self.root, [])
        self.assertEqual([(f.code, f.path) for f in report.findings],
                         [("MISSING_PATH", "docs/入门 指南.md")])

    def test_findings_and_python_symbols_without_importing_code(self):
        self.write("src/api.py", "raise RuntimeError('never import')\n"
                   "class Client:\n    async def send(self): pass\n")
        self.write("skills/api/SKILL.md", "`src/api.py::Client.send`\n`src/api.py::Client.old`\n"
                   "`src/missing/`\n`python 'scripts/missing task.py'`\n")
        self.assertEqual([(f.line, f.code) for f in scan(self.root, []).findings],
                         [(2, "MISSING_SYMBOL"), (3, "MISSING_PATH"), (4, "MISSING_PATH")])

    def test_manifest_script_manager_and_dependencies(self):
        self.write("SKILL.md", "`npm run verify`\n`pnpm run test`\n"
                   "`node-dep:@example/sdk`\n`node-dep:removed`\n"
                   "`python-dep:Example_SDK`\n`python-dep:dev-pkg`\n`python-dep:removed`\n")
        self.write("package.json", json.dumps({
            "scripts": {"test": "node --test"}, "devDependencies": {"@example/sdk": "1"}
        }))
        self.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        self.write("pyproject.toml", '[project.optional-dependencies]\nextras=["Example.SDK>=1"]\n'
                   '[dependency-groups]\ndev=["dev_pkg>=2", {include-group = "qa"}]\n')
        self.write("requirements.txt", "# comment\n\n-r other.txt\n")
        self.assertEqual([(f.line, f.code) for f in scan(self.root, []).findings],
                         [(1, "PACKAGE_MANAGER"), (1, "MISSING_SCRIPT"),
                          (4, "MISSING_DEPENDENCY"), (7, "MISSING_DEPENDENCY")])

    def test_yaml_comments_non_shell_fences_and_external_links(self):
        self.write("SKILL.md", "---\ndescription: '`old.yml`'\n---\n"
                   "<!-- hidden `old.py` -->\n```python\npython scripts/old.py\n```\n"
                   "[external](https://example.com/test) [same page](#section)\n"
                   "~~~bash\n$ python scripts/old.py\n~~~\n")
        self.assertEqual([(f.line, f.code) for f in scan(self.root, []).findings],
                         [(10, "MISSING_PATH")])

    def test_escape_repository_and_no_changes_after_scan(self):
        (self.parent / "outside.py").write_bytes(b"not a skill input")
        self.write("SKILL.md", "`../outside.py`\n[escape](../outside.py)\n")
        files_before = {p.relative_to(self.root): p.read_bytes()
                        for p in self.root.rglob("*") if p.is_file()}
        report = self.cli("--format", "json")
        self.assertEqual(report.returncode, 1, report.stderr)
        findings = json.loads(report.stdout)["findings"]
        self.assertEqual([(f["line"], f["code"]) for f in findings],
                         [(1, "OUTSIDE_REPOSITORY"), (2, "OUTSIDE_REPOSITORY")])
        self.assertEqual(files_before, {p.relative_to(self.root): p.read_bytes()
                                       for p in self.root.rglob("*") if p.is_file()})

    def test_cli_formats_and_exit_codes(self):
        self.write("SKILL.md", "`src/old.py`\n")
        output = self.cli("--format", "github")
        self.assertEqual(output.returncode, 1, output.stderr)
        self.assertIn("::error file=SKILL.md,line=1,title=MISSING_PATH::", output.stdout)
        missing = self.cli("--skills", "unknown")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("missing or outside", missing.stderr)
        self.write("src/old.py", "")
        self.assertEqual(self.cli().returncode, 0)

    def test_malformed_manifest_is_a_scan_error(self):
        self.write("SKILL.md", "`npm run test`\n")
        self.write("package.json", '{"scripts":[]}')
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("expected an object for scripts", result.stderr)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True, timeout=20)

    @unittest.skipUnless(shutil.which("git"), "Git is required for diff mode")
    def test_git_rename_changed_manifest_untracked_file_and_unaffected_skill(self):
        self.git("init", "-q")
        self.git("config", "user.name", "SkillDrift Tests")
        self.git("config", "user.email", "skilldrift-tests@example.invalid")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        self.write("skills/api/SKILL.md", "`src/旧 file.py`\n")
        self.write("skills/scripts/SKILL.md", "`npm run test`\n")
        self.write("skills/untracked/SKILL.md", "`src/new file.py`\n")
        self.write("skills/unchanged/SKILL.md", "`src/known.py`\n")
        self.write("src/旧 file.py", "def old(): return 1\n")
        self.write("src/known.py", "def known(): return 2\n")
        self.write("package.json", '{"scripts":{"test":"node --test"}}')
        self.git("add", "skills", "src", "package.json")
        self.git("commit", "-qm", "Baseline")
        self.git("mv", "--", "src/旧 file.py", "src/新 file.py")
        self.write("package.json", '{"packageManager":"pnpm@10","scripts":{"test":"node --test"}}')
        self.write("src/new file.py", "def create(): return 3\n")
        report = scan(self.root, [], git_changes(self.root, "HEAD"))
        self.assertEqual((report.discovered_skills, report.checked_skills), (4, 3))
        self.assertEqual([i.skill for i in report.affected_skills], [
            "skills/api/SKILL.md", "skills/scripts/SKILL.md", "skills/untracked/SKILL.md"
        ])
        self.assertIn("src/新 file.py", report.findings[0].suggestion)
        self.assertEqual(report.findings[1].code, "PACKAGE_MANAGER")
        self.assertEqual(self.cli("--base", "--invalid").returncode, 2)


if __name__ == "__main__":
    unittest.main()
