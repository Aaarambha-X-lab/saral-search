#!/usr/bin/env bash
set -euo pipefail

# Generate the SBOM and scan for known vulnerabilities.
#
#   ./ops/bin/sbom.sh              # write dist/sbom.json, then audit
#   ./ops/bin/sbom.sh --audit-only # just the CVE scan
#
# WHY RUNTIME-ONLY: we ship self-hosted software into a customer's VPC, so the
# question they ask is "what is running on my infrastructure, and is any of it
# vulnerable?". pytest and ruff are not on their infrastructure. Auditing dev
# dependencies produces findings nobody can act on and trains everyone to ignore
# the report -- which is how a real finding gets missed.
#
# A dev-dependency CVE is still a supply-chain risk to US, but that is a
# different question with a different answer (it threatens our build, not their
# deployment) and it does not belong in the artefact handed to a customer.

cd "$(dirname "$0")/../.."
mkdir -p dist

REQS="dist/requirements-runtime.txt"

# --no-dev: runtime only. --no-hashes: pip-audit and cyclonedx both read the
# pins, and hashes make the file unreadable for a human reviewing what ships.
uv export --no-dev --no-hashes --no-emit-project --format requirements-txt > "$REQS"

echo "runtime dependencies: $(grep -c '==' "$REQS")"

if [[ "${1:-}" != "--audit-only" ]]; then
  # CycloneDX 1.6 JSON: what procurement and most scanners expect.
  uv run cyclonedx-py requirements "$REQS" -o dist/sbom.json 2>/dev/null
  components=$(python3 -c "import json;print(len(json.load(open('dist/sbom.json')).get('components',[])))")
  echo "SBOM written: dist/sbom.json ($components components, CycloneDX 1.6)"
fi

echo
echo "=== known vulnerabilities ==="
# Audits the INSTALLED environment rather than the requirements file: pip-audit
# builds a throwaway virtualenv for `-r`, and that fails under uv-managed
# Pythons (ensurepip aborts). The installed environment is a superset -- it
# includes dev packages -- so anything reported here that is NOT in
# dist/requirements-runtime.txt does not ship to a customer.
uv run pip-audit --progress-spinner off
