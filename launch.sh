#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -x "$project_dir/.venv-qt/bin/python" ]]; then
  echo '请先运行 bash install-ubuntu.sh。' >&2
  exit 1
fi
cd -- "$project_dir"
export QT_QUICK_CONTROLS_STYLE=Basic
if [[ $# == 0 ]]; then
  exec "$project_dir/.venv-qt/bin/python" -m robomaster_dual gui
else
  exec "$project_dir/.venv-qt/bin/python" -m robomaster_dual "$@"
fi
