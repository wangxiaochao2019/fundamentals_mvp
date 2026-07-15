#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
cd "$PROJECT_ROOT"

set +u
USER_ZSHRC="${ZDOTDIR:-${HOME}}/.zshrc"
if [[ ! -f "$USER_ZSHRC" ]]; then
  echo "[investor_daily_push] 用户 zsh 配置文件不存在。"
  exit 1
fi
source "$USER_ZSHRC"
set -u

PYTHONPATH=src ./.venv/bin/python -m fmvp.cli portfolio-daily \
600519 000333 600900 \
000858 000568 600809 \
000651 600690 002032 \
000400 688676 600312 002270 600845 000977

PYTHONPATH=src ./.venv/bin/python -m fmvp.cli telegram-send --send
