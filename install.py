#!/usr/bin/env python3
"""Install SafeClaude locally from an extracted source tree. No network calls."""
import argparse
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import uuid

SOURCE = Path(__file__).resolve().parent / "skills" / "safeclaude"
FILES = ("SKILL.md", "agents/openai.yaml", "references/checks.md",
         "scripts/safeclaude.py", "scripts/verge.js")


def refuse(condition):
    if condition:
        raise ValueError()


def exists(p):
    return os.path.lexists(str(p))


def check_dir(path):
    st = path.lstat()
    refuse(not stat.S_ISDIR(st.st_mode) or getattr(st, "st_file_attributes", 0) & 1024)
    if os.name != "nt":
        refuse(st.st_uid != os.geteuid() or st.st_mode & 0o022)


def collect(folder, installed=False):
    if installed:
        check_dir(folder)
        refuse(set(str(f.relative_to(folder).as_posix()) for f in folder.rglob("*")
                   if f.is_symlink() or not f.is_dir()) != set(FILES))
    data = {}
    for item in FILES:
        p = folder / item
        refuse(folder.is_symlink() or p.parent.is_symlink() or not stat.S_ISREG(p.lstat().st_mode)
               or p.stat().st_size > 256000)
        if installed:
            check_dir(p.parent)
        data[item] = p.read_bytes()
    refuse("name: safeclaude" not in data["SKILL.md"].decode().split("---")[1].splitlines())
    return data


def main():
    cli = argparse.ArgumentParser(description="安装、检查或停用 SafeClaude，不联网，不改代理。")
    cli.add_argument("--target", choices=("claude", "codex"), default="claude")
    opt = cli.add_mutually_exclusive_group()
    opt.add_argument("--check", action="store_true", help="只对比已安装文件")
    opt.add_argument("--disable", action="store_true", help="将现有安装移入个人归档")
    args = cli.parse_args()
    need_dir = ".claude" if args.target == "claude" else ".agents"
    base = Path.home() / need_dir
    skills = base / "skills"
    dest = skills / "safeclaude"
    data = collect(SOURCE)
    for path in (base, skills):
        if exists(path):
            check_dir(path)
        elif not (args.check or args.disable):
            path.mkdir(mode=0o700)
        else:
            sys.exit("当前目标尚未安装。")
    if exists(dest):
        saved = collect(dest, True)
        if saved != data:
            sys.exit("已有同名目录，文件与本版不同。请先保留并移出原目录，未覆盖。")
        if args.disable:
            archive = base / "safeclaude-archive"
            archive.mkdir(mode=0o700, exist_ok=True)
            check_dir(archive)
            dest.rename(archive / uuid.uuid4().hex)
            print("已停用并保留归档。独立启动入口、浏览器资料和运行中的会话均未改变。")
        else:
            print("本版已安装，文件一致。")
        return
    if args.check or args.disable:
        sys.exit("当前目标尚未安装。")
    stage = Path(tempfile.mkdtemp(dir=base, prefix=".sc-install-"))
    try:
        for item, payload in data.items():
            dst = stage / item
            dst.parent.mkdir(mode=0o700, exist_ok=True)
            dst.write_bytes(payload)
            if os.name != "nt":
                dst.chmod(0o600)
        refuse(collect(stage, True) != data or exists(dest))
        stage.rename(dest)
    finally:
        if exists(stage):
            shutil.rmtree(stage)
    print("已安装到 ~/" + need_dir + "/skills/safeclaude。未改动网络。")
    print("新会话中输入 " + ("/safeclaude 检查环境" if args.target == "claude"
                                else "$safeclaude 检查环境"))


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit("请使用 Python 3.9 或更高版本。")
    try:
        main()
    except (OSError, ValueError, IndexError, RuntimeError):
        sys.exit("已停止。请核对文件完整性、目录所有权和写入权限，未覆盖已有内容。")
