#!/usr/bin/env bash
set -euo pipefail

# Pure Bash + curl Tako dynamic catalog client (zero Python / Node / jq dependency).
# Uses GET /api/catalog (plus GET /v1/models for --mine) and provides Model Plaza links.

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage:
  tako-catalog.sh [summary|list|info|plaza] [options]

Commands:
  summary                      Show 8-capability overview, Model Plaza links & latest models (default)
  list                         List live models, CNY pricing & params (filterable via API)
  info <model_id>              Show full card, Model Plaza link & pure curl example for one model
  plaza [query_or_capability]  Print Model Plaza, Pareto, Rankings, Playground & Docs URLs (offline)

Options:
  --capability, -c <cap>       Filter by capability: image|video|music|tts|asr|search|systemone|chat
  --query, --search, -q <kw>   Search model id, vendor, description, or tags
  --limit <N>                  Limit returned models count
  --mine                       Show models authorized for $TAKO_API_KEY via GET /v1/models
  --json                       Request JSON output instead of plain text
  --refresh                    Accepted for compatibility (requests live server endpoint directly)
  --timeout <sec>              HTTP timeout in seconds (default 15)

Environment:
  TAKO_BASE_URL                Default https://tako.shiroha.tech
  TAKO_API_KEY                 Only required for --mine
EOF
}

url_encode() {
  local raw="$1"
  local i len ch hex out=""
  local old_lc="${LC_ALL:-}"
  LC_ALL=C
  len=${#raw}
  for ((i = 0; i < len; i++)); do
    ch="${raw:$i:1}"
    case "$ch" in
      [a-zA-Z0-9._~-]) out="${out}${ch}" ;;
      *)
        printf -v hex '%%%02X' "'$ch"
        out="${out}${hex}"
        ;;
    esac
  done
  if [[ -n "$old_lc" ]]; then
    LC_ALL="$old_lc"
  else
    unset LC_ALL
  fi
  printf '%s' "$out"
}

lower_ascii() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

is_plaza_cap() {
  case "$1" in
    image|video|audio|chat|reason|vision|code|embed) return 0 ;;
    *) return 1 ;;
  esac
}

print_plaza_links() {
  local base="$1"
  local target="${2:-}"
  cat <<EOF
Tako 模型广场与在线工具（免登录浏览公开模型与人民币价格）：
- 模型广场（Model Plaza）：${base}/pricing
- 帕累托前沿（性价比对比）：${base}/pricing/pareto
- 模型榜单（Rankings）：${base}/rankings
- 在线游乐场（Playground）：${base}/playground
- 官方文档（Docs）：${base}/docs
- Tako Switch（桌面端 6 合 1 MCP）：${base}/tako-switch
EOF
  if [[ -n "$target" ]]; then
    local lc encoded
    lc="$(lower_ascii "$target")"
    case "$lc" in
      tts|asr)
        printf -- '- 按能力筛选模型广场（audio）：%s/pricing?caps=audio\n' "$base"
        ;;
      music|search|systemone)
        printf -- '- 按能力检索模型广场（%s）：%s/pricing?q=%s\n' "$lc" "$base" "$(url_encode "$lc")"
        ;;
      *)
        if is_plaza_cap "$lc"; then
          printf -- '- 按能力筛选模型广场（%s）：%s/pricing?caps=%s\n' "$lc" "$base" "$lc"
        else
          encoded="$(url_encode "$target")"
          printf -- '- 搜索模型广场：%s/pricing?q=%s\n' "$base" "$encoded"
          if [[ "$target" != *"/"* ]]; then
            printf -- '- 模型详情直达：%s/pricing/%s\n' "$base" "$encoded"
          fi
        fi
        ;;
    esac
  fi
}

cmd="summary"
if [[ $# -gt 0 ]]; then
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    summary|list|info|plaza)
      cmd="$1"
      shift
      ;;
  esac
fi

capability=""
query=""
limit=""
mine=0
json_out=0
timeout_sec=15
positional=()
orig_args=("$cmd" "$@")

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -c|--capability)
      capability="${2:-}"
      shift 2
      ;;
    -q|--query|--search)
      query="${2:-}"
      shift 2
      ;;
    --limit)
      limit="${2:-}"
      shift 2
      ;;
    --mine)
      mine=1
      shift
      ;;
    --json)
      json_out=1
      shift
      ;;
    --refresh)
      shift
      ;;
    --timeout)
      timeout_sec="${2:-15}"
      shift 2
      ;;
    --)
      shift
      while [[ $# -gt 0 ]]; do
        positional+=("$1")
        shift
      done
      ;;
    -*)
      echo "unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      positional+=("$1")
      shift
      ;;
  esac
done

base="${TAKO_BASE_URL:-https://tako.shiroha.tech}"
base="${base%/}"

if [[ "$cmd" == "plaza" ]]; then
  target=""
  if [[ ${#positional[@]} -gt 0 ]]; then
    target="${positional[0]}"
  fi
  print_plaza_links "$base" "$target"
  exit 0
fi

if [[ "$mine" -eq 1 ]]; then
  if [[ -z "${TAKO_API_KEY:-}" ]]; then
    echo "TAKO_API_KEY is required when using --mine" >&2
    exit 1
  fi
  exec curl -fsS --max-redirs 0 --max-time "$timeout_sec" \
    -H "Authorization: Bearer ${TAKO_API_KEY}" \
    -H "Accept: application/json" \
    "${base}/v1/models"
fi

if [[ "$cmd" == "info" ]]; then
  if [[ ${#positional[@]} -lt 1 ]]; then
    echo "info requires <model_id>" >&2
    usage >&2
    exit 2
  fi
fi

query_args=()
if [[ "$json_out" -eq 0 ]]; then
  query_args+=(--data-urlencode "format=text")
fi
if [[ "$cmd" == "info" ]]; then
  query_args+=(--data-urlencode "model=${positional[0]}")
fi
if [[ -n "$capability" ]]; then
  query_args+=(--data-urlencode "capability=${capability}")
fi
if [[ -n "$query" ]]; then
  query_args+=(--data-urlencode "q=${query}")
fi
if [[ -n "$limit" ]]; then
  if [[ ! "$limit" =~ ^[0-9]+$ || "$limit" -le 0 ]]; then
    echo "--limit must be a positive integer: $limit" >&2
    exit 2
  fi
  query_args+=(--data-urlencode "limit=${limit}")
fi

tmp_body="$(mktemp "${TMPDIR:-/tmp}/tako-catalog.XXXXXX")"
trap 'rm -f "$tmp_body"' EXIT

accept_header="text/plain, application/json"
if [[ "$json_out" -eq 1 ]]; then
  accept_header="application/json"
fi

http_code="$(curl -sS --max-redirs 0 --max-time "$timeout_sec" \
  -H "Accept: ${accept_header}" \
  -H "User-Agent: tako-skill/2.1" \
  -o "$tmp_body" -w '%{http_code}' \
  --get ${query_args[@]+"${query_args[@]}"} \
  "${base}/api/catalog")" || {
    echo "Failed to fetch ${base}/api/catalog via curl" >&2
    exit 1
  }

if [[ "$http_code" == "404" && -f "$script_dir/tako_catalog.py" ]] && command -v python3 >/dev/null 2>&1; then
  # Optional fallback only when talking to an older gateway without GET /api/catalog
  body_preview="$(cat "$tmp_body")"
  case "$body_preview" in
    *'"not found"'*|*'not found in Tako public catalog'*)
      printf '%s\n' "$body_preview" >&2
      exit 1
      ;;
  esac
  exec python3 "$script_dir/tako_catalog.py" "${orig_args[@]}"
fi

if [[ "$http_code" -lt 200 || "$http_code" -ge 300 ]]; then
  cat "$tmp_body" >&2
  echo "HTTP ${http_code} from ${base}/api/catalog" >&2
  exit 1
fi

cat "$tmp_body"
if [[ "$json_out" -eq 1 ]]; then
  echo
fi
