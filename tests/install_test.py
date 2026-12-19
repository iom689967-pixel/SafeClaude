"""Exercise the public installer in temporary user directories."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="SC home ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.dest = self.home/".claude/skills/safeclaude"

    def cmd(self, *args, rc=0):
        out = subprocess.run([sys.executable, "-I", "-B", str(ROOT/"install.py"), *args],
                             cwd=self.home, env={"HOME":str(self.home),"PATH":"/usr/bin:/bin",
                             "LANG":"C.UTF-8"}, capture_output=True, text=True)
        self.assertEqual(out.returncode, rc, out.stdout+out.stderr)
        return out.stdout

    def test_install(self):
        self.cmd("--check",rc=1)
        self.assertEqual(list(self.home.iterdir()), [])
        self.cmd()
        self.cmd("--check")
        self.assertTrue((self.dest/"scripts/audit_mac.py").is_file())
        self.assertTrue((self.dest/"references/existing.md").is_file())
        self.assertIn("文件一致",self.cmd())
        self.assertFalse((self.home/".safeclaude").exists())
        self.assertTrue((self.dest/"SKILL.md").is_file())
        self.cmd("--target","codex")
        self.cmd("--target","codex","--check")
        self.cmd("--disable")
        self.assertFalse(self.dest.exists())
        self.assertTrue((self.home/".agents/skills/safeclaude/SKILL.md").is_file())

    def test_refuse_unknown(self):
        self.cmd()
        (self.dest/"local.txt").write_text("keep")
        self.cmd(rc=1)
        self.cmd("--disable",rc=1)
        self.cmd("--upgrade",rc=1)
        self.assertEqual((self.dest/"local.txt").read_text(),"keep")

    def test_refuse_edits(self):
        self.cmd()
        (self.dest/"scripts/safeclaude.py").write_text("local edits")
        self.cmd(rc=1)
        self.cmd("--disable",rc=1)
        self.cmd("--upgrade",rc=1)
        self.assertEqual((self.dest/"scripts/safeclaude.py").read_text(),"local edits")

    def test_symlink(self):
        (self.home/".claude").symlink_to(self.home)
        self.cmd(rc=1)
        self.assertFalse((self.home/"skills").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
