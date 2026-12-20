#!/usr/bin/env python3
"""Install SafeClaude locally from an extracted source tree. No network calls."""
import argparse
import hashlib
import os
from pathlib import Path
import runpy
import shutil
import stat
import sys
import tempfile
import uuid

SOURCE = Path(__file__).resolve().parent / "skills" / "safeclaude"
FIRST = ("SKILL.md", "agents/openai.yaml", "references/checks.md",
         "scripts/safeclaude.py", "scripts/verge.js")


FILES = FIRST + ("scripts/audit_mac.py", "references/existing.md")
# Upgrade exact public packages only. Never replace user additions.
FIRST_DIGESTS = (
    "095d2d91f8e1fc0c48aaeebf0c48ab5b016d2915b4b8665baf94738dcc9d6004",
    "260d1325f2d1e026af7aff166a51fa3b8320949434483638645c349ad8be7ee6",
    "b12dc29149924fa9d1d4706592bed32edcf6c54a545c159fa0b8293c2cdeb5e4",
    "2aefa80f3a20361432da8c8769b7d30725347b9003fd51742d94a8694b57558c",
    "104c3b22f43faa653b317a8b3caa6a932bfaa5532b37ae1194973d61ada5dbb9",
)
V2_DIGESTS = (
    "a494a01c2e08e7fb6f6d7757ad6add8f1e21ca214b8be0c228213dc60aaf20de",
    "a257d49509ac2c19cdcdf131d353bad280c8e0534b6234ab0e47dc1c4d1d6e74",
    "37741e85c621a11b24b85c9b6208cd920e2fd3fa400ceb9ff524f592f85f3042",
    "240bdf205bee7dba77b13586d7a36cd14500297bccd602b98a319d690bce4077",
    "104c3b22f43faa653b317a8b3caa6a932bfaa5532b37ae1194973d61ada5dbb9",
    "1b2fe03b506604678d808ff887e9c0d4d9bdd3c78be08440beaded75e380f275",
    "1f491d5617390c7a8fa673e1011a2dc62bd9ebdf4b000400b19d044702ee56e2",
)
V3_DIGESTS = (
    "e523f653af050720a4afe1f05fc8646598d79961211ce29fee991f3848e34e99",
    "adfebcc7d86358e4d2c512e756dffcb92d24bce9b96118ed6301fb1aca5ec9dc",
    "869b548f3c9fa339a6c04550a8b65018ee03d0beab69a41f102aa43fb14d8635",
    "b80b00f16a9b4bd3628b6d877a1ed58c7e50bb37d39d1627143b642c9bc4dcf8",
) + V2_DIGESTS[4:]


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
    items = FILES
    if installed:
        check_dir(folder)
        files = set(f.relative_to(folder).as_posix() for f in folder.rglob("*")
                    if f.is_symlink() or not f.is_dir())
        if files == set(FIRST):
            items = FIRST
        refuse(files != set(items))
    data = {}
    for item in items:
        p = folder / item
        refuse(folder.is_symlink() or p.parent.is_symlink() or not stat.S_ISREG(p.lstat().st_mode)
               or p.stat().st_size > 256000)
        if installed:
            check_dir(p.parent)
        data[item] = p.read_bytes()
    refuse("name: safeclaude" not in data["SKILL.md"].decode().split("---")[1].splitlines())
    return data


def main():
    cli = argparse.ArgumentParser(description="安装、检查或停用 SafeClaude。安装本身不联网。", allow_abbrev=False)
    cli.add_argument("--target", choices=("claude", "codex"), default="claude")
    opt = cli.add_mutually_exclusive_group()
    opt.add_argument("--upgrade", action="store_true", help="仅从未改动的 0.1.0、0.2.0 或 0.3.0 升级，保留旧版")
    opt.add_argument("--menu", action="store_true", help="打开本机交互菜单，等待选择")
    opt.add_argument("--check", action="store_true", help="只对比已安装文件")
    opt.add_argument("--disable", action="store_true", help="将现有安装移入个人归档")
    args = cli.parse_args()
    if args.menu:
        collect(SOURCE)
        def install(target):
            root = Path.home() / (".claude" if target == "claude" else ".agents")
            upgrading = exists(root / "skills/safeclaude")
            try:
                manage(argparse.Namespace(target=target, check=False, disable=False, upgrade=upgrading))
            except SystemExit as exc:
                print(exc)
        runpy.run_path(str(SOURCE/"scripts/safeclaude.py"))["menu"](install)
        return
    manage(args)


def manage(args):
    need_dir = ".claude" if args.target == "claude" else ".agents"
    base = Path.home() / need_dir
    skills = base / "skills"
    dest = skills / "safeclaude"
    data = collect(SOURCE)
    for path in (base, skills):
        if exists(path):
            check_dir(path)
        elif not (args.check or args.disable or args.upgrade):
            path.mkdir(mode=0o700)
        else:
            sys.exit("当前目标尚未安装。")
    previous = None
    if exists(dest):
        saved = collect(dest, True)
        is_first = set(saved) == set(FIRST) and tuple(
            hashlib.sha256(saved[name]).hexdigest() for name in FIRST) == FIRST_DIGESTS
        known = set(saved) == set(FILES) and tuple(
            hashlib.sha256(saved[name]).hexdigest() for name in FILES) in (V2_DIGESTS, V3_DIGESTS)
        if saved != data and not (args.upgrade and (is_first or known)):
            sys.exit("已有同名目录且文件不同。原版 0.1.0、0.2.0 或 0.3.0 可加 --upgrade。手工修改须先保留，未覆盖。")
        if saved == data and not args.disable:
            print("本版已安装，文件一致。")
            return
        archive = base / "safeclaude-archive"
        archive.mkdir(mode=0o700, exist_ok=True)
        check_dir(archive)
        previous = archive / uuid.uuid4().hex
        if args.disable:
            dest.rename(previous)
            print("已停用并保留归档。独立启动入口、浏览器资料和运行中的会话均未改变。")
            return
    elif args.check or args.disable or args.upgrade:
        sys.exit("当前目标尚未安装。")
    stage = Path(tempfile.mkdtemp(dir=base, prefix=".sc-install-"))
    try:
        for item, payload in data.items():
            dst = stage / item
            dst.parent.mkdir(mode=0o700, exist_ok=True)
            dst.write_bytes(payload)
            if os.name != "nt":
                dst.chmod(0o600)
        refuse(collect(stage, True) != data)
        if previous:
            refuse(collect(dest, True) != saved or exists(previous))
            dest.rename(previous)
        try:
            refuse(exists(dest))
            stage.rename(dest)
        except BaseException:
            if previous and not exists(dest):
                previous.rename(dest)
            raise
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
