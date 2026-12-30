#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
PY="${PYTHON:-python}"

usage() {
  cat <<'EOF'
Usage: run.sh <command> [args...]

Commands:
  verify           Run the hidden verifier (verifier/run.sh -q). Requires WASHKIT_VERIFY_ADMIN_URL.
  visible          Run washkit visible backend tests. Requires WASHKIT_DATABASE_URL (disposable seeded DB).
  frontend         Build (tsc + vite) and run vitest 2.
  frontend-e2e     Run Playwright E2E (needs backend 8233 + vite preview 4173 running).
  offline-install  Install backend requirements from wheelhouse/ into the current Python environment.
  equivalence      Compare card_ledger/refunds between two candidate backend directories.
                   Args: --reference-backend DIR --second-backend DIR [--out FILE]

Environment:
  PYTHON                          Python 3.13 interpreter (default: python)
  WASHKIT_VERIFY_ADMIN_URL        PostgreSQL admin URL for template/test databases
  WASHKIT_DATABASE_URL            SQLAlchemy URL for the visible-test database
  WASHKIT_NOW / WASHKIT_TEST_CLOCK Injectable clock controls (see TASK.md)

No credentials are stored in this repository.
EOF
}

cmd="${1:-verify}"
if [ $# -gt 0 ]; then shift; fi

case "$cmd" in
  verify)
    exec bash verifier/run.sh -q "$@"
    ;;
  visible)
    if [ -z "${WASHKIT_DATABASE_URL:-}" ]; then
      echo "WASHKIT_DATABASE_URL is required for visible tests" >&2
      exit 2
    fi
    cd washkit/backend
    exec "$PY" -m pytest -q "$@"
    ;;
  frontend)
    cd washkit/frontend
    npm run build
    npm test
    ;;
  frontend-e2e)
    cd washkit/frontend
    npm run e2e "$@"
    ;;
  offline-install)
    exec "$PY" -m pip install --no-index --find-links wheelhouse -r washkit/backend/requirements.txt "$@"
    ;;
  equivalence)
    exec "$PY" tools/equivalence_check.py "$@"
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
