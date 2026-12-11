#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  cat >&2 <<'EOF'
python3 not found: tako-image.sh is an optional helper.
Use pure HTTP curl directly instead (see references/images.md):
  curl -fsS "$TAKO_BASE_URL/v1/images/generations" \
    -H "Authorization: Bearer $TAKO_API_KEY" \
    -H "Content-Type: application/json" \
    -d '{"model":"doubao-seedream-5.5","prompt":"a coral ceramic mug"}'
EOF
  exit 127
fi
exec python3 "$script_dir/tako_image.py" "$@"
