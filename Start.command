#!/bin/sh
# Run the local menu without changing the current project directory.
set -u
dir=$(CDPATH='' cd -P "$(dirname "$0")" && pwd) || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' "需要 Python 3.9 或更新版本。请从 https://www.python.org/downloads/ 获取。"
    exit 1
fi
exec python3 -I -B "$dir/install.py" --menu
