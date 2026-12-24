---
name: tako-skill
description: Use Tako via pure HTTP curl (zero Node or Python required) for live model catalog discovery (dynamic models, Chinese descriptions, capability schemas, CNY pricing, and Model Plaza links via GET /api/catalog), billed web search with sources, image generation/editing (multi-reference edits, transparent background PNG, and Mask inpainting across Seedream 5.5, Wan 2.6, GPT-Image, Gemini, Grok, Nano Banana), video generation/editing (text-to-video, image-to-video, first/last-frame interpolation, multi-reference consistency, audio-video sync across Seedance 2.0, Happywan, Omni 1.2, Grok), Bingtang TTS / emotion-instructed speech / zero-shot voice cloning / ASR / Lyria 3.5 music, cross-model consultation, and System One decisions. Use when the user wants these tasks through Tako; not for ordinary chat.
---

# Tako Skill

Use one Tako user Key for live model discovery, Model Plaza browsing, search, images, video, audio/music (TTS, voice clone, ASR, music), cross-model consultation, and structured decisions.

**Zero Node / Python dependency for core workflows**: every endpoint below works directly with **plain HTTP `curl`**, and `scripts/tako-catalog.sh`, `scripts/tako-search.sh`, `scripts/tako-systemone.sh`, and `scripts/tako-usage.sh` are **100% pure Bash + `curl`**. Optional Python helpers (`tako-image.sh`, `tako-video.sh`, `tako-audio.sh`, `tako-consult.sh`) are convenience wrappers when Python 3 is available.

Desktop clients (Claude Desktop, Codex Desktop, Google Antigravity) can also mount Tako's built-in 6-in-1 Super MCP directly via [Tako Switch](https://tako.shiroha.tech/tako-switch).

## Setup

The user configures `TAKO_API_KEY` with the complete console value, preserving its prefix. If missing, ask for it to be configured locally; never ask them to paste it into a public conversation. Do not print or commit credentials.

- Default root: `https://tako.shiroha.tech`; override with `TAKO_BASE_URL`.
- API auth: `Authorization: Bearer $TAKO_API_KEY`.
- `/v1` and `/api/v1` are compatible prefixes for `/v1/*` endpoints. Native Gemini uses `/v1beta`.
- Core discovery & calls require **only `curl`** (zero Node or Python needed). Resolve helper script paths relative to this skill's directory if using them.
- Human installation and first-use instructions: [getting started](docs/getting-started.md).

## Dynamic Model Discovery & Model Plaza (Pure `curl` First)

Do **not** rely on hardcoded static model lists — Tako adds new models and updates pricing regularly (`doubao-seedream-5.5`, `wan2.6-t2i`, `doubao-seedance-2.0`, `happywan-prime`, etc.). Whenever the user asks *"what models are available"*, wants a recommendation, asks for CNY pricing, or specifies a newly released model, query the live API directly with pure `curl` (no API key needed for public catalog discovery):

```bash
BASE="${TAKO_BASE_URL:-https://tako.shiroha.tech}"

# 1. All-in-one 8-capability overview, latest models, CNY prices & Model Plaza links
curl -fsS "$BASE/api/catalog?format=text"

# 2. List all live models in a capability (image|video|music|tts|asr|search|systemone|chat)
curl -fsS "$BASE/api/catalog?capability=image&format=text"
curl -fsS "$BASE/api/catalog?capability=video&format=text"

# 3. Search by keyword or inspect a single model card + ready-to-run curl example
curl -fsS "$BASE/api/catalog?q=seedance&format=text"
curl -fsS "$BASE/api/catalog?model=doubao-seedream-5.5&format=text"

# 4. Check models actually enabled for the current TAKO_API_KEY
curl -fsS -H "Authorization: Bearer $TAKO_API_KEY" "$BASE/v1/models"
```

Equivalent pure-Bash wrapper commands (still zero Node/Python):
- `./scripts/tako-catalog.sh summary`
- `./scripts/tako-catalog.sh list --capability image` (`--search <kw>`, `--mine`, `--json`)
- `./scripts/tako-catalog.sh info doubao-seedream-5.5`
- `./scripts/tako-catalog.sh plaza [query_or_cap]`

### Model Plaza & Web Entry Points

| Surface | URL (replace base if `TAKO_BASE_URL` is custom) | Purpose |
| --- | --- | --- |
| **Model Plaza（模型广场）** | `https://tako.shiroha.tech/pricing` | Full live model cards, Chinese descriptions, real-time CNY pricing, capability filters (`?caps=image`, `?caps=video`, `?caps=audio`, `?caps=chat`), keyword search (`?q=<model>`), and per-model detail pages (`/pricing/<model_id>`) |
| **Pareto Frontier（帕累托前沿）** | `https://tako.shiroha.tech/pricing/pareto` | Interactive price-vs-capability frontier & value comparison |
| **Rankings（模型榜单）** | `https://tako.shiroha.tech/rankings` | Live usage & popularity leaderboard |
| **Playground（在线游乐场）** | `https://tako.shiroha.tech/playground` | Visual multi-modal testbed for prompts and capabilities |
| **Docs（官方文档）** | `https://tako.shiroha.tech/docs` | API guides, onboarding, and client integrations |
| **Tako Switch** | `https://tako.shiroha.tech/tako-switch` | One-click 6-in-1 Super MCP installer for desktop agents |

## Choose the workflow

Read the relevant reference before constructing the request; load other references only when the task needs them.

| Task | Read | Pure `curl` API (Zero Dependency) | Optional Script |
| --- | --- | --- | --- |
| Discover live models, CNY prices & Model Plaza links | [catalog](references/catalog.md) | `GET /api/catalog?format=text` (+ `capability`/`q`/`model`), `GET /v1/models` | `scripts/tako-catalog.sh` (pure bash) |
| Check token or billing usage (read-only) | [usage](references/usage.md) | `GET /api/usage/token/`, `/v1/dashboard/billing/*` | `scripts/tako-usage.sh` (pure bash) |
| Search and cite sources | [search](references/search.md) | `POST /v1/search` | `scripts/tako-search.sh` (pure bash) |
| Generate or edit images | [images](references/images.md) | `POST /v1/images/generations`, `POST /v1/images/edits` | `scripts/tako-image.sh` (Python 3) |
| Generate, edit, or extend video | [video](references/video.md) | `POST /v1/videos/generations` (`/edits`, `/extensions`) → poll `GET /v1/videos/{id}` → `GET /v1/videos/{id}/content` | `scripts/tako-video.sh` (Python 3) |
| TTS (`冰糖`), voice clone, ASR, or music (`lyria-3.5`) | [audio](references/audio.md) | `POST /v1/audio/speech`, `/v1/audio/transcriptions`, `/v1/flow/music/generations` | `scripts/tako-audio.sh` (Python 3) |
| Consult a second model for code/architecture critique | [consult](references/consult.md) | `POST /v1/chat/completions` (`gpt-6.2-sol`) | `scripts/tako-consult.sh` (Python 3) |
| Classify, route, score, or judge urgency | [System One](references/systemone.md) | `POST /v1/systemone` (`jev-latest` / `clef`) | `scripts/tako-systemone.sh` (pure bash) |

## Quick Pure `curl` Recipes (Zero Node / Python Required)

### 1) Web Search & System One & Usage
```bash
# Discover currently enabled search providers (live from API, zero key required)
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=search&format=text"

# Billed web search (omit provider for auto/aggregate, or pass e.g. tencent|aws|deepseek|google|grok|grok_x)
curl -fsS "$TAKO_BASE_URL/v1/search" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"query":"capital of Japan","count":5}'

# Structured System One decision (Choice / Score / Noul)
curl -fsS "$TAKO_BASE_URL/v1/systemone" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"jev-latest","state":"Payment webhook timed out","questions":{"urgent":{"type":"noul","instructions":"Is this urgent?"}}}'

# Read-only quota check
curl -fsS -H "Authorization: Bearer $TAKO_API_KEY" "$TAKO_BASE_URL/api/usage/token/"
```

### 2) Images (`gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, `doubao-seedream-5.5`, `wan2.6-t2i`, `nano-banana-2.1`)
- Check live image models & per-resolution CNY prices first: `curl -fsS "$TAKO_BASE_URL/api/catalog?capability=image&format=text"` (or open `$TAKO_BASE_URL/pricing?caps=image`).
- Capabilities supported across live models: text-to-image, multi-reference editing (`images[]` URLs/data-URIs or repeatable `-F image=@...`, up to 10 refs on `doubao-seedream-5.5`), `--size 1.5K/2K/4K`, `background=transparent|opaque|auto`, `output_format=png|jpeg`, transparent-alpha PNG `mask` inpainting, `watermark`, `seed`, `guidance_scale`.
- Pure `curl`:
```bash
# Text-to-image (Seedream 5.5 2K transparent PNG)
curl -fsS "$TAKO_BASE_URL/v1/images/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"doubao-seedream-5.5","prompt":"a coral ceramic mug, minimal studio lighting","size":"2K","background":"transparent","output_format":"png","watermark":false}'

# Multi-reference / mask edit via multipart curl (zero Python)
curl -fsS "$TAKO_BASE_URL/v1/images/edits" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -F "model=doubao-seedream-5.5" \
  -F "prompt=place the mug from image1 onto the wooden table in image2" \
  -F "image[]=@input/mug.webp" \
  -F "image[]=@input/cabin.webp"
```
(When Python 3 is installed, optional `./scripts/tako-image.sh` automatically decodes `b64_json` or downloads image URLs safely and supports `--models a,b` parallel comparison.)

### 3) Video (`kling-4.5-preview`, `muse-video-2`, `pixverse-v7`, `doubao-seedance-2.6`, `doubao-seedance-2.0`, `happywan`, `grok-imagine-video-1.5`, `omni-1.2-flash`)
- Check live video models & per-second CNY prices first: `curl -fsS "$TAKO_BASE_URL/api/catalog?capability=video&format=text"` (or open `$TAKO_BASE_URL/pricing?caps=video`).
- Capabilities: text-to-video, image-to-video (`image`), first/last-frame interpolation (`image` + `last_frame`, prompt optional), character consistency (`reference_images` / `reference_image_urls`, cite `@image0` `@image1`), MP4 editing (`POST /v1/videos/edits` or `mode="edit"`), MP4 extension (`POST /v1/videos/extensions`, 2–10s), audio-video sync (`happywan*`, `doubao-seedance-2.0*`, `omni-1.2-flash`).
- Pure `curl` submit → poll → download workflow:
```bash
# Submit task
curl -fsS "$TAKO_BASE_URL/v1/videos/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"doubao-seedance-2.0-fast","prompt":"Camera slowly pushes in toward a sunlit wooden desk","duration":5,"resolution":"720p","aspect_ratio":"16:9"}'

# Poll status with returned {id}
curl -fsS -H "Authorization: Bearer $TAKO_API_KEY" "$TAKO_BASE_URL/v1/videos/{id}"

# Download MP4 once completed (follow redirects ONLY if not leaking Authorization, or download signed CDN URL without Authorization header)
curl -fsSL "$TAKO_BASE_URL/v1/videos/{id}/content" -H "Authorization: Bearer $TAKO_API_KEY" -o output.mp4
```
(When Python 3 is installed, optional `./scripts/tako-video.sh` automates submission, polling, CDN-safe download, `--image`, `--last-frame`, repeatable `--ref-image`, `--edit-video`, `--extend-video`, and `--extra-json`.)

### 4) Speech (`冰糖` TTS, ASR) & Music (`lyria-3.5`)
```bash
# TTS directly to MP3 via pure curl
curl -fsS "$TAKO_BASE_URL/v1/audio/speech" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"mimo-v2.5-tts","input":"你好，我是冰糖。","voice":"冰糖","response_format":"mp3"}' \
  -o bingtang.mp3

# ASR transcription via pure curl
curl -fsS "$TAKO_BASE_URL/v1/audio/transcriptions" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -F "model=speech_asr" -F "file=@bingtang.mp3"

# Music generation (Lyria 3.5) -> poll GET /v1/flow/tasks/{id}
curl -fsS "$TAKO_BASE_URL/v1/flow/music/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"lyria-3.5","prompt":"Warm acoustic indie folk, clear vocals, 108 bpm"}'
```
(Optional `./scripts/tako-audio.sh` adds `--instructions` auto-switching to `mimo-v2.5-tts-instruct`, `--voice-sample` cloning, and Lyria task polling.)

## Deliver and recover

- Dynamic catalog first: verify model availability, descriptions, and CNY pricing via `GET /api/catalog?format=text` (or `./scripts/tako-catalog.sh`) and link users to Model Plaza (`$TAKO_BASE_URL/pricing`) when exploring options.
- No automatic retries on paid calls (images, video, audio); save task IDs / JSON responses before considering a new paid request.
- Send `TAKO_API_KEY` only to `$TAKO_BASE_URL`, never to image/video CDN download URLs. Troubleshooting: [common questions](docs/troubleshooting.md).
