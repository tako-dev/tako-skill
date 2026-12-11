---
name: tako-skill
description: Use Tako for live model catalog discovery (dynamic models, Chinese descriptions, capability schemas, and CNY pricing via API), billed web search with sources, image generation/editing (including multi-reference edits, transparent background PNG, and Mask inpainting across Seedream 5.5, Wan 2.6, GPT-Image, Gemini, Grok, Nano Banana), video generation/editing (text-to-video, image-to-video, first/last-frame interpolation, multi-reference consistency, audio-video sync across Seedance 2.0, Happywan, Omni 1.2, Grok), Bingtang TTS / emotion-instructed speech / zero-shot voice cloning / ASR / Lyria 3.5 music, cross-model consultation, and System One decisions. Use when the user wants these tasks through Tako; not for ordinary chat.
---

# Tako Skill

Use one Tako user Key for live model discovery, search, images, video, audio/music (TTS, voice clone, ASR, music), cross-model consultation and structured decisions. Preserve the user's chosen model and task. Calls may consume account or subscription quota (catalog discovery via `/api/catalog` or `/api/pricing` is public and free).

Desktop clients (Claude Desktop, Codex Desktop, Google Antigravity) can also mount Tako's built-in 6-in-1 Super MCP directly via [Tako Switch](https://tako.shiroha.tech/tako-switch).

## Setup

The user configures `TAKO_API_KEY` with the complete console value, preserving its prefix. If missing, ask for it to be configured locally; never ask them to paste it into a public conversation. Do not print or commit credentials.

- Default root: `https://tako.shiroha.tech`; override with `TAKO_BASE_URL`.
- API auth: `Authorization: Bearer $TAKO_API_KEY`.
- `/v1` and `/api/v1` are compatible prefixes for the endpoints below. Native Gemini uses `/v1beta`.
- Helpers require Bash and Python 3 (standard library only; search/System One/usage also use curl). Resolve script paths relative to this skill's directory, not the user's project directory.
- Human installation and first-use instructions: [getting started](docs/getting-started.md).

## Dynamic Model Discovery (Always Check Live First)

Do **not** treat static model names or prices in docs as complete — Tako regularly adds new models (such as `doubao-seedream-5.5`, `wan2.6-t2i`, `doubao-seedance-2.0`, `happywan-prime`, etc.). Whenever the user asks *"what models are available"*, wants a recommendation, asks for CNY pricing, or specifies a newly released model:

1. Run `./scripts/tako-catalog.sh summary` for a compact 8-capability overview.
2. Run `./scripts/tako-catalog.sh list --capability <image|video|music|tts|asr|search|systemone|chat>` (add `--mine` to filter by `GET /v1/models` when `TAKO_API_KEY` is set) for live descriptions, supported schemas, and CNY pricing.
3. Run `./scripts/tako-catalog.sh info <model>` for full details and a ready-to-run helper command.

## Choose the workflow

Read the relevant reference before constructing the request; load other references only when the task needs them.

| Task | Read | Helper / API |
| --- | --- | --- |
| Discover live models, descriptions, schemas & CNY prices | [catalog](references/catalog.md) | `scripts/tako-catalog.sh`; `GET /api/catalog` (fallback `/api/pricing`) + `GET /v1/models` |
| Check token or billing usage | [usage](references/usage.md) | `scripts/tako-usage.sh`; read-only `GET /api/usage/token/` or billing endpoints |
| Search and cite sources | [search](references/search.md) | `scripts/tako-search.sh`; `POST /v1/search` |
| Generate an image | [images](references/images.md) | `scripts/tako-image.sh generate`; `POST /v1/images/generations` |
| Compare several image models in one go | [parallel comparison](references/images.md#多模型并行对比) | `scripts/tako-image.sh generate --models a,b,c`; MCP `models: [...]` |
| Edit one or multiple reference images (plus optional mask) | [images](references/images.md) | `scripts/tako-image.sh edit` (repeatable `--image`, optional `--mask`) or `POST /v1/images/edits` |
| Generate a video (text-to-video or image-to-video) | [video](references/video.md) | `scripts/tako-video.sh generate`; `POST /v1/videos/generations` then poll `GET /v1/videos/{id}` |
| First/last-frame interpolation or multi-reference consistency | [video](references/video.md) | `generate --image --last-frame`; `--ref-image` repeatable, cite `@image0`/`@image1` in the prompt |
| Edit or extend an existing MP4 | [video](references/video.md) | `generate --edit-video` → `POST /v1/videos/edits`; `generate --extend-video` (2–10s) → `POST /v1/videos/extensions` |
| Synthesize speech (default Bingtang), emotion instruct, or zero-shot voice clone | [audio](references/audio.md) | `scripts/tako-audio.sh tts`; `POST /v1/audio/speech` |
| Transcribe speech / audio to text (ASR) | [audio](references/audio.md) | `scripts/tako-audio.sh asr`; `POST /v1/audio/transcriptions` |
| Generate or edit music (`lyria-3.5`: create, cover, extend, replace, split stems) | [audio](references/audio.md) | `scripts/tako-audio.sh music`; `POST /v1/flow/music/generations` or `POST /v1/responses` |
| Consult a second model for architecture/code critique | [consult](references/consult.md) | `scripts/tako-consult.sh`; `POST /v1/chat/completions` (`gpt-6.2-sol`) |
| Classify, route, score or judge urgency | [System One](references/systemone.md) | `scripts/tako-systemone.sh` for one Noul; direct `POST /v1/systemone` for other question types |

Use `scripts/tako-consult.sh` when you need a second frontier model to challenge assumptions, inspect concurrency/edge cases, or review code; use `System One` (`jev-latest` / `clef`) for deterministic `Choice`/`Score`/`Noul` schema decisions. Do not substitute chat-completions for search or System One.

## Images: defaults and live-extensible parameters

- Discover live image models and exact per-resolution CNY prices via `./scripts/tako-catalog.sh list --capability image`.
- Default model `gpt-image-2.5-sunburst`. Notable models currently live on Tako include:
  - `doubao-seedream-5.5`: text-to-image and multi-reference editing (up to 10 reference images via repeatable `--image`), `1024x1024` / `1.5K` / `2K` (`2048x2048`) / `4K`, `--background transparent|opaque|auto`, `--output-format png|jpeg`, `--seed`, `--guidance-scale`, `--watermark`/`--no-watermark`.
  - `wan2.6-t2i`: fast Chinese/English text-to-image (`1024x1024`, `1024x1792`, `1792x1024`; text-to-image only, no reference edits).
  - `gpt-image-2` / `gpt-image-2.5-flare` / `gpt-image-2.5-sunburst`: text-to-image, single/multi-reference edits, `--mask` transparent-alpha PNG inpainting, `--quality`, `--background`.
  - `nano-banana-2.1`: up to 5 reference images, `--aspect-ratio`, `--upscale 1k|2k|4k`, `--thinking low|medium|high`.
  - `grok-imagine-image-quality` (up to 3 reference images via JSON) & `gemini-3.1-flash-image` / `gemini-3-pro-image` (native `/v1beta` `generateContent`).
- `tako-image.sh` accepts repeatable `--image` (for multi-reference edits), optional PNG `--mask`, `--background`, `--output-format`, `--quality`, `--watermark`/`--no-watermark`, `--seed`, `--guidance-scale`, `--upscale`, `--thinking`, and `--extra-json '{...}'` so newly onboarded models work immediately without helper edits.
- Parallel comparison: `--models a,b,c` (2–4 models) runs one paid request per model and suffixes saved files automatically.

Minimal helper invocation from the skill directory:

```bash
./scripts/tako-image.sh generate "a coral ceramic mug, warm product photography" \
  --model doubao-seedream-5.5 --size 2K --background transparent --output-format png \
  --out response.json --save-image output/mug.png

# Multi-reference edit with repeatable --image
./scripts/tako-image.sh edit "place @image1 mug in @image2 morning sunlight" \
  --image input/mug.webp --image input/cabin.webp \
  --model doubao-seedream-5.5 --save-image output/composite.png
```

## Video: defaults and live-extensible parameters

- Discover live video models and per-second CNY pricing via `./scripts/tako-catalog.sh list --capability video`.
- Default `grok-imagine-video-1.5` (`480p`, 5s; supports `1080p`, 1–15s generation/edit and 2–10s extension). Other live video families include:
  - `doubao-seedance-2.0` (4–15s, `480p`/`720p`/`1080p`/`4k`, first/last frames & multi-ref) and `-fast` / `-mini` (`480p`/`720p`); optional `--watermark`/`--no-watermark` and `21:9` aspect ratio.
  - `happywan` & `happywan-prime` (`480p`/`720p`/`1080p`, audio-video sync, 2–45s or `--duration -1` smart duration, first/last frames & multi-ref).
  - `omni-1.2-flash` (`360p`/`720p` default/`1080p`/`4k`, 3–15s, audio-video sync, up to 5 `--ref-image`).
- Any newly added video model on Tako works directly with `--model <name>` and `--extra-json '{...}'` without helper updates.
- Video tasks are asynchronous: `generate` submits, polls until `SUCCESS`/`done`, then downloads the MP4 from `/v1/videos/{id}/content`. Persist `--out` so timed-out polls can resume via `tako-video.sh status <task_id>`.

```bash
./scripts/tako-video.sh generate "镜头从晨光木桌缓慢推近陶瓷茶杯，电影感微距" \
  --model doubao-seedance-2.0-fast --duration 5 --resolution 720p \
  --out task.json --save-video output/mug.mp4
```

## Audio: defaults and input boundaries

- Discover live audio/music models via `./scripts/tako-catalog.sh list --capability tts`, `asr`, or `music`.
- `tts <text>` calls `POST /v1/audio/speech` with default `--model mimo-v2.5-tts`, `--voice 冰糖`, `--format mp3` (`mp3|wav|opus`), optional `--speed`, `--instructions` (auto-switches to `mimo-v2.5-tts-instruct`), `--voice-sample` (≤10MB, auto-switches to `mimo-v2.5-tts-voiceclone`), required `--save-audio`.
- `asr <audio_file>` calls `POST /v1/audio/transcriptions` (`speech_asr`) and prints recognized `text`.
- `music [prompt]` calls `POST /v1/flow/music/generations` (`--model lyria-3.5`: `generate` / `cover` / `extend` / `replace` / `split_stems`), polls `GET /v1/flow/tasks/{id}`, and downloads artifacts.

## External consultation & System One

- `tako-consult.sh "<question>"` calls `POST /v1/chat/completions` (`gpt-6.2-sol`) for second-opinion architecture/code critique.
- `tako-systemone.sh` / `POST /v1/systemone` (`jev-latest` / `clef`) runs deterministic `Choice`/`Score`/`Noul` schema judgments.

## Deliver and recover

- Dynamic catalog first: verify model availability, descriptions, and CNY pricing with `./scripts/tako-catalog.sh` before recommending or calling a model.
- No automatic retries on paid calls (images, video, audio); save `--out` and reuse completed responses/task IDs before considering a new paid request.
- Send `TAKO_API_KEY` only to the configured API root, never to image/video CDNs. Troubleshooting: [common questions](docs/troubleshooting.md).
