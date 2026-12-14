"""skills/ 的机械校验：frontmatter、引用、命令名、环境中立、语言。

语义正确性靠走查（.agent/plan-s13-skills.md §5），这里只挡可判定的漂移。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
EXPECTED = ("dvstack-flow", "dvstack-tb", "dvstack-testplan", "dvstack-debug")
SUBCOMMANDS = {"init", "sync", "lint", "build", "run", "wave", "formal", "regress",
               "coverage", "gate", "testplan"}

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
REF_RE = re.compile(r"(?<![\w/.\-])references/[A-Za-z0-9_.\-]+\.md")
PATH_RE = re.compile(r"\b(?:docs|src|examples|tests|skills|\.agent)/[A-Za-z0-9_./\-]+")
DV_RE = re.compile(r"\bdv\s+([a-z][a-z0-9-]*)")
ABS_RE = re.compile(r"(?<![\w$])/(?:Users|home|opt|tools|private)/")
SECRET_RE = re.compile(r"ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
                       r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|Bearer\s+[A-Za-z0-9._\-]{20,}")
CJK_RE = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
FENCE_RE = re.compile(r"```.*?```", re.S)
INLINE_RE = re.compile(r"`[^`\n]*`")


def skill_files():
    return sorted(SKILLS.rglob("*.md"))


def prose(text: str) -> str:
    """去掉围栏代码块与行内代码：引用的工具原文（中文报错、命令）不算正文语言。"""
    return INLINE_RE.sub(" ", FENCE_RE.sub(" ", text))


def repo_paths(text: str):
    for m in PATH_RE.finditer(text):
        tok = m.group(0).rstrip(".")
        if "<" in tok or "*" in tok or "..." in tok or tok.endswith("/"):
            continue
        yield tok


class TestSkills(unittest.TestCase):
    def test_expected_dirs_and_readme(self):
        self.assertTrue(SKILLS.is_dir(), "skills/ missing")
        self.assertTrue((SKILLS / "README.md").is_file())
        for name in EXPECTED:
            self.assertTrue((SKILLS / name / "SKILL.md").is_file(), f"{name}/SKILL.md missing")

    def test_frontmatter(self):
        for name in EXPECTED:
            path = SKILLS / name / "SKILL.md"
            text = path.read_text()
            m = FRONTMATTER_RE.match(text)
            self.assertIsNotNone(m, f"{path}: missing YAML frontmatter")
            fields = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M))
            self.assertEqual(fields.get("name"), name, f"{path}: name must equal directory name")
            desc = fields.get("description", "")
            self.assertTrue(desc.strip(), f"{path}: empty description")
            self.assertLessEqual(len(desc), 1024, f"{path}: description too long")

    def test_reference_links_exist(self):
        for path in skill_files():
            # references/... 一律相对 skill 根（含 SKILL.md 的目录）解析
            base = path.parent if (path.parent / "SKILL.md").is_file() else path.parent.parent
            for ref in REF_RE.findall(path.read_text()):
                self.assertTrue((base / ref).is_file(), f"{path}: broken reference {ref}")

    def test_repo_paths_exist(self):
        for path in skill_files():
            for tok in repo_paths(path.read_text()):
                self.assertTrue((ROOT / tok).exists(), f"{path}: repo path not found: {tok}")

    def test_dv_subcommands_valid(self):
        for path in skill_files():
            for sub in DV_RE.findall(path.read_text()):
                self.assertIn(sub, SUBCOMMANDS, f"{path}: unknown dv subcommand '{sub}'")

    def test_no_machine_specific_paths(self):
        for path in skill_files():
            hits = ABS_RE.findall(path.read_text())
            self.assertFalse(hits, f"{path}: machine-specific absolute path: {hits}")

    def test_no_secrets(self):
        for path in skill_files():
            self.assertIsNone(SECRET_RE.search(path.read_text()), f"{path}: secret-like string")

    def test_prose_is_english(self):
        for path in skill_files():
            hits = CJK_RE.findall(prose(path.read_text()))
            self.assertFalse(hits, f"{path}: CJK in prose (quote tool output in code spans): {hits[:8]}")


if __name__ == "__main__":
    unittest.main()
