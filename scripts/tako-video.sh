#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  cat >&2 <<'EOF'
python3 not found: tako-video.sh is an optional helper.
Use pure HTTP curl directly instead (see references/video.md):
  curl -fsS "$TAKO_BASE_URL/v1/videos/generations" \
    -H "Authorization: Bearer $TAKO_API_KEY" \
    -H "Content-Type: application/json" \
    -d '{"model":"doubao-seedance-2.0-fast","prompt":"Camera slowly pushes in","duration":5}'
  # Then poll GET $TAKO_BASE_URL/v1/videos/{id} and download /v1/videos/{id}/content
EOF
  exit 127
fi
exec python3 "$script_dir/tako_video.py" "$@"
