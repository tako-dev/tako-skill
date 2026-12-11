#!/usr/bin/env bash
set -euo pipefail

# Pure Bash + curl System One helper (zero Python / Node / jq dependency).

usage() {
  cat <<'EOF'
Usage: tako-systemone.sh <state> [noul-question] [--model jev-latest|clef]

Sends one Noul question to POST /v1/systemone.

Requires TAKO_API_KEY. Optional TAKO_BASE_URL (default https://tako.shiroha.tech).
Zero Python/Node dependency: pure bash + awk + curl.
EOF
}

json_escape() {
  VAL="$1" awk 'BEGIN {
    s = ENVIRON["VAL"]
    gsub(/\\/, "\\\\", s)
    gsub(/"/, "\\\"", s)
    gsub(/\r/, "\\r", s)
    gsub(/\t/, "\\t", s)
    gsub(/\n/, "\\n", s)
    printf "\"%s\"", s
  }'
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
  usage
  exit 0
fi

state=""
question="Is this a greeting?"
model="jev-latest"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model)
      model="${2:-jev-latest}"
      shift 2
      ;;
    --)
      shift
      while [[ $# -gt 0 ]]; do
        if [[ -z "$state" ]]; then
          state="$1"
        else
          question="$1"
        fi
        shift
      done
      ;;
    -*)
      echo "unknown flag: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [[ -z "$state" ]]; then
        state="$1"
      else
        question="$1"
      fi
      shift
      ;;
  esac
done

if [[ -z "$state" ]]; then
  echo "state is required" >&2
  usage >&2
  exit 2
fi
if [[ -z "${TAKO_API_KEY:-}" ]]; then
  echo "TAKO_API_KEY is required" >&2
  exit 1
fi

base="${TAKO_BASE_URL:-https://tako.shiroha.tech}"
base="${base%/}"

state_json="$(json_escape "$state")"
model_json="$(json_escape "$model")"
q_json="$(json_escape "$question")"
body="{\"state\":${state_json},\"model\":${model_json},\"questions\":{\"greeting\":{\"type\":\"noul\",\"instructions\":${q_json}}}}"

curl -fsS --max-redirs 0 "$base/v1/systemone" \
  -H "Authorization: Bearer ${TAKO_API_KEY}" \
  -H "Content-Type: application/json" \
  -d "$body"
echo
