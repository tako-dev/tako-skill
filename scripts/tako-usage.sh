#!/usr/bin/env bash
set -euo pipefail

# Pure Bash + curl read-only quota and billing helper (zero Python / Node / jq dependency).

usage() {
  cat <<'HELP'
Usage: tako-usage.sh [token|billing]

Reads usage without generating a request (pure bash + curl, no Python/Node needed).
  token   current API token quota, model limits and expiry (default)
  billing user billing subscription and aggregate usage endpoints

Requires TAKO_API_KEY. Optional TAKO_BASE_URL (default https://tako.shiroha.tech).
The key is sent only to the Tako API root; responses are printed to stdout.
HELP
}

mode="${1:-token}"
if [[ "$mode" == "-h" || "$mode" == "--help" ]]; then
  usage
  exit 0
fi
if [[ "$mode" != "token" && "$mode" != "billing" ]]; then
  echo "unknown mode: $mode" >&2
  usage >&2
  exit 2
fi
if [[ -z "${TAKO_API_KEY:-}" ]]; then
  echo "TAKO_API_KEY is required" >&2
  exit 1
fi

base="${TAKO_BASE_URL:-https://tako.shiroha.tech}"
base="${base%/}"

if [[ "$mode" == "token" ]]; then
  curl -fsS --max-redirs 0 "${base}/api/usage/token/" \
    -H "Authorization: Bearer ${TAKO_API_KEY}" \
    -H "Accept: application/json"
  echo
  exit 0
fi

tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/tako-usage.XXXXXX")"
trap 'rm -rf "$tmp_dir"' EXIT

curl -fsS --max-redirs 0 "${base}/v1/dashboard/billing/subscription" \
  -H "Authorization: Bearer ${TAKO_API_KEY}" \
  -H "Accept: application/json" >"$tmp_dir/subscription.json"
curl -fsS --max-redirs 0 "${base}/v1/dashboard/billing/usage" \
  -H "Authorization: Bearer ${TAKO_API_KEY}" \
  -H "Accept: application/json" >"$tmp_dir/usage.json"

sub_json="$(tr -d '\n\r' <"$tmp_dir/subscription.json")"
use_json="$(tr -d '\n\r' <"$tmp_dir/usage.json")"
printf '{"subscription": %s, "usage": %s}\n' "${sub_json:-null}" "${use_json:-null}"
