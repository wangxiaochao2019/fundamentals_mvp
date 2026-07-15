#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "用法：bash scripts/investor_run.sh 600519 贵州茅台"
  exit 1
fi

STOCK="$1"
NAME="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
DECISION_LOG="${FMVP_DECISION_LOG_PATH:-}"
SCORECARD="data/marts/${STOCK}_${NAME}_scorecard.md"
CARD="data/marts/${STOCK}_${NAME}_obsidian_card.md"

if [ -z "$DECISION_LOG" ]; then
  echo "[investor_run] 请先设置 FMVP_DECISION_LOG_PATH。"
  exit 1
fi

cd "$PROJECT_ROOT"

echo "[investor_run] project_root=resolved_from_script"
echo "[investor_run] decision_log=configured_via_FMVP_DECISION_LOG_PATH"
echo "[investor_run] scorecard=$SCORECARD"
echo "[investor_run] obsidian_card=$CARD"
echo

if [ ! -f "$DECISION_LOG" ]; then
  echo "[investor_run] FMVP_DECISION_LOG_PATH 指向的文件不存在。"
  exit 1
fi

echo "===== decision_log 最新 40 行 ====="
tail -n 40 "$DECISION_LOG"
echo

echo "===== fmvp run ====="
PYTHONPATH=src ./.venv/bin/python -m fmvp.cli run "$STOCK" --name "$NAME"
echo

if [ ! -f "$SCORECARD" ]; then
  echo "[investor_run] scorecard 生成失败：$SCORECARD"
  exit 1
fi

echo "===== scorecard 上次决策 ====="
grep -n "上次决策\|时间：\|结论：\|核心原因" "$SCORECARD" || true
echo

echo "===== scorecard diff/snapshot/变化 ====="
grep -n "snapshot\|diff\|Diff\|变化" "$SCORECARD" | head -n 40 || true
echo

if [ -f "$CARD" ]; then
  echo "===== Obsidian card 前 80 行 ====="
  sed -n '1,80p' "$CARD"
else
  echo "[investor_run] 未找到 Obsidian card：$CARD"
fi
