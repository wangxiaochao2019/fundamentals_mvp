#!/usr/bin/env bash
set -u

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIVERSE="$PROJECT_ROOT/config/investor_universe.csv"

cd "$PROJECT_ROOT" || exit 1

echo "[investor_batch_run] project_root=$PROJECT_ROOT"
echo "[investor_batch_run] universe=$UNIVERSE"

if [ ! -f "$UNIVERSE" ]; then
  echo "[investor_batch_run] ERROR: universe file not found: $UNIVERSE"
  exit 1
fi

./.venv/bin/python - <<'PY'
from pathlib import Path
import csv
import subprocess
import sys

project = Path.cwd()
universe = project / "config" / "investor_universe.csv"
rows = []

with universe.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)
    required = {"stock", "name", "status"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        print(f"[investor_batch_run] ERROR: missing columns: {sorted(missing)}")
        sys.exit(1)
    for row in reader:
        stock = str(row.get("stock", "")).strip()
        name = str(row.get("name", "")).strip()
        status = str(row.get("status", "")).strip().lower()
        if not stock or not name:
            continue
        if status != "active":
            continue
        if len(stock) < 6 and stock.isdigit():
            stock = stock.zfill(6)
        rows.append((stock, name, row))

if not rows:
    print("[investor_batch_run] ERROR: no active stocks in universe")
    sys.exit(1)

summary = []

for stock, name, row in rows:
    print("\n" + "=" * 80)
    print(f"[investor_batch_run] RUN {stock} {name}")
    print("=" * 80)
    cmd = ["bash", "scripts/investor_run.sh", stock, name]
    try:
        proc = subprocess.run(
            cmd,
            cwd=project,
            text=True,
            capture_output=True,
            timeout=300,
        )
        ok = proc.returncode == 0
        print(proc.stdout)
        if proc.stderr:
            print("STDERR:")
            print(proc.stderr)
        summary.append((stock, name, ok, proc.returncode))
    except subprocess.TimeoutExpired:
        print(f"[investor_batch_run] TIMEOUT: {stock} {name}")
        summary.append((stock, name, False, "TIMEOUT"))

print("\n" + "=" * 80)
print("[investor_batch_run] SUMMARY")
print("=" * 80)

for stock, name, ok, code in summary:
    status = "OK" if ok else f"FAIL({code})"
    print(f"{status}\t{stock}\t{name}")

failed = [(s, n, c) for s, n, ok, c in summary if not ok]
if failed:
    print("\n[investor_batch_run] FAILED ITEMS:")
    for stock, name, code in failed:
        print(f"- {stock} {name} returncode={code}")
    sys.exit(2)

print("\n[investor_batch_run] all active stocks completed.")
PY
