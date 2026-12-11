#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  cat >&2 <<'EOF'
python3 not found: tako-audio.sh is an optional helper.
Use pure HTTP curl directly instead (see references/audio.md):
  curl -fsS "$TAKO_BASE_URL/v1/audio/speech" \
    -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
    -d '{"model":"mimo-v2.5-tts","input":"你好","voice":"冰糖","response_format":"mp3"}' -o speech.mp3
EOF
  exit 127
fi
exec python3 "$script_dir/tako_audio.py" "$@"
