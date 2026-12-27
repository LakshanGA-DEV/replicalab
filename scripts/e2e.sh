#!/usr/bin/env bash
# Starts API, worker and web in a temporary folder, runs the demonstration and the browser tests.
# E2E_SANDBOX=process runs without Docker. The repository experiment of the demonstration is then left out.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
for port in 3000 8000; do
  if (exec 3<> "/dev/tcp/127.0.0.1/$port") 2> /dev/null; then
    echo "Port $port is in use. Stop the running installation first, or the tests would run against it." >&2
    exit 1
  fi
done
work=$(mktemp -d)
export REPLICALAB_DATABASE_URL="sqlite:///$work/app.db" REPLICALAB_STORAGE_DIR="$work/storage" REPLICALAB_RUNTIME_DIR="$work/runtime"
export REPLICALAB_SANDBOX="${E2E_SANDBOX:-docker}" REPLICALAB_AUTH_RATE_LIMIT_PER_MINUTE=500 REPLICALAB_RATE_LIMIT_PER_MINUTE=6000
export DEMO_PASSWORD="e2e-$(date +%s)-password"
pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true; rm -rf "$work"' EXIT
cd "$root/backend"
uv run replicalab demo --password "$DEMO_PASSWORD" > "$work/demo.json"
uv run replicalab evaluate --split held-out > /dev/null
export PAPER_WITH_MANY_RESULTS="$work/many.pdf"
uv run python ../scripts/paper_with_many_results.py "$PAPER_WITH_MANY_RESULTS"
export CODE_ARCHIVE="$work/code.zip"
printf 'learning_rate = 0.03\nbatch_size = 64\nfor epoch in range(12):\n    loss.backward()\n' > "$work/train.py"
(cd "$work" && python3 -m zipfile -c code.zip train.py)
uv run replicalab serve > "$work/api.log" 2>&1 & pids+=($!)
uv run replicalab worker > "$work/worker.log" 2>&1 & pids+=($!)
cd "$root/frontend"
npm run build > "$work/build.log" 2>&1 || { cat "$work/build.log"; exit 1; }
node node_modules/next/dist/bin/next start > "$work/web.log" 2>&1 & pids+=($!)
for _ in $(seq 60); do curl -fs http://localhost:3000/login > /dev/null && curl -fs http://127.0.0.1:8000/health/ready > /dev/null && break; sleep 1; done
npx playwright test "$@"
