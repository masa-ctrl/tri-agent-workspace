#!/bin/sh
# 新規プロジェクト作成ラッパー（macOS / Linux / Git Bash 用）
# 使い方: sh .devconfig/new-project.sh <category>/<project_name> [options]
# 処理の本体は devctl.py にあり、ここでは引数をそのまま渡すだけにする。
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

for PYTHON in python3 python; do
    # 名前だけ存在する Windows ストアのスタブや古い版を避けるため、実際に起動して確かめる。
    if "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        exec "$PYTHON" "$SCRIPT_DIR/devctl.py" new-project "$@"
    fi
done

echo "エラー: Python 3.9 以上が見つかりません" >&2
exit 1
