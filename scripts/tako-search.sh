#!/usr/bin/env bash
set -euo pipefail

# Pure Bash + curl web search helper (zero Python / Node / jq dependency).

usage() {
  cat <<'EOF'
Usage: tako-search.sh <query> [--provider <name>] [--count N]

Optional --provider values: auto (default), tencent (腾讯), aws (亚马逊), deepseek, google, grok, grok_x, xiaomi, groq.
Discover live enabled providers via: ./scripts/tako-catalog.sh list --capability search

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

query=""
provider=""
count=5

while [[ $# -gt 0 ]]; do
  case "$1" in
    --provider)
      provider="${2:-}"
      shift 2
      ;;
    --count)
      count="${2:-5}"
      shift 2
      ;;
    --)
      shift
      while [[ $# -gt 0 ]]; do
        if [[ -n "$query" ]]; then
          query+=" $1"
        else
          query="$1"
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
      if [[ -n "$query" ]]; then
        query+=" $1"
      else
        query="$1"
      fi
      shift
      ;;
  esac
done

if [[ -z "$query" ]]; then
  echo "query is required" >&2
  usage >&2
  exit 2
fi
if [[ ! "$count" =~ ^[0-9]+$ || "$count" -le 0 ]]; then
  echo "--count must be a positive integer: $count" >&2
  exit 2
fi
if [[ -z "${TAKO_API_KEY:-}" ]]; then
  echo "TAKO_API_KEY is required" >&2
  exit 1
fi

base="${TAKO_BASE_URL:-https://tako.shiroha.tech}"
base="${base%/}"

q_json="$(json_escape "$query")"
if [[ -n "$provider" ]]; then
  p_json="$(json_escape "$provider")"
  body="{\"query\":${q_json},\"count\":${count},\"provider\":${p_json}}"
else
  body="{\"query\":${q_json},\"count\":${count}}"
fi

curl -fsS --max-redirs 0 "$base/v1/search" \
  -H "Authorization: Bearer ${TAKO_API_KEY}" \
  -H "Content-Type: application/json" \
  -d "$body"
echo
