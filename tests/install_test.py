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

    def cmd(self, *args, rc=0, stdin=""):
        out = subprocess.run([sys.executable, "-I", "-B", str(ROOT/"install.py"), *args],
                             cwd=self.home, env={"HOME":str(self.home),"PATH":"/usr/bin:/bin",
                             "LANG":"C.UTF-8"}, capture_output=True, text=True, input=stdin, timeout=12)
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

    def test_menu_dry_run(self):
        out = self.cmd("--menu",stdin="1\n2\n7\nno\n8\nno\n\n")
        self.assertIn("本机状态",out)
        self.assertIn("模拟通过",out)
        self.assertFalse(list(self.home.iterdir()))

    def test_menu_install_both(self):
        self.cmd("--menu",stdin="7\nyes\n8\nyes\n\n")
        self.cmd("--check")
        self.cmd("--target","codex","--check")
        self.assertFalse((self.home/".safeclaude").exists())

    def test_menu_keeps_edits(self):
        self.cmd()
        p=self.dest/"SKILL.md"
        p.write_text(p.read_text()+"\nkeep my edits\n")
        self.assertIn("未覆盖",self.cmd("--menu",stdin="7\nyes\n\n"))
        self.assertIn("keep my edits",p.read_text())

    def test_posix_menu_unrelated_cwd(self):
        out=subprocess.run(["/bin/sh", str(ROOT/"Start.command")],cwd=self.home,
                           env={"HOME":str(self.home),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},
                           input="1\n\n",timeout=10,text=True,capture_output=True)
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertIn("本机状态",out.stdout)
        self.assertEqual(list(self.home.iterdir()),[])


if __name__ == "__main__":
    unittest.main(verbosity=2)
