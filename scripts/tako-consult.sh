#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  cat >&2 <<'EOF'
python3 not found: tako-consult.sh is an optional helper.
Use pure HTTP curl directly instead (see references/consult.md):
  curl -fsS "$TAKO_BASE_URL/v1/chat/completions" \
    -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
    -d '{"model":"gpt-6.2-sol","messages":[{"role":"user","content":"Review this design"}]}'
EOF
  exit 127
fi
exec python3 "$script_dir/tako_consult.py" "$@"
