# Tako Skill

用同一把 Tako 用户 API Key，**仅靠标准 HTTP `curl`（零 Node / 零 Python 依赖）** 即可为你的 AI 助手解锁 **动态模型发现、模型广场联动与全栈多模态超能力**：实时模型与人民币价格目录、生图与多图/Mask 精修、视频生成与编辑、冰糖语音与声音克隆、AI 音乐创作、实时联网溯源，以及跨模型外脑会诊与结构化决策。

[快速开始](docs/getting-started.md) · [动态目录与模型广场](references/catalog.md) · [图片与提示词](references/images.md) · [视频生成](references/video.md) · [冰糖语音与音乐](references/audio.md) · [网页搜索](references/search.md) · [外脑会诊](references/consult.md) · [System One](references/systemone.md) · [用量与额度](references/usage.md)

## 模型广场与站点入口

| 页面 / 能力 | 直达链接 | 用途说明 |
| --- | --- | --- |
| **模型广场（Model Plaza）** | https://tako.shiroha.tech/pricing | 浏览全部上线模型、中文介绍、按量/按次人民币实时计价；支持能力筛选 `?caps=image|video|audio|chat`、搜索 `?q=<关键词>`、单模型详情 `/pricing/<model_id>` |
| **帕累托前沿** | https://tako.shiroha.tech/pricing/pareto | 同等能力下的价格与性能性价比前沿对比 |
| **模型榜单** | https://tako.shiroha.tech/rankings | 平台热门与高频调用模型排行 |
| **在线游乐场** | https://tako.shiroha.tech/playground | 免写代码直接体验多模态能力 |
| **官方文档** | https://tako.shiroha.tech/docs | 接口规范、CLI 集成与充值额度说明 |
| **Tako Switch（桌面 MCP）** | https://tako.shiroha.tech/tako-switch | Claude Desktop / Codex Desktop / Antigravity 一键挂载 6 合 1 超级 MCP |

## 核心特点：纯 `curl` 零依赖 + 动态模型目录

- **零运行环境门槛**：全部核心发现与 API 调用均可直接用一条 **纯 HTTP `curl`** 完成，无需安装 Node、Python、SDK 或 `jq`。
- **四个纯 Bash + `curl` 核心脚本**：[`tako-catalog.sh`](scripts/tako-catalog.sh)、[`tako-search.sh`](scripts/tako-search.sh)、[`tako-systemone.sh`](scripts/tako-systemone.sh)、[`tako-usage.sh`](scripts/tako-usage.sh) 不依赖 Python 或 Node。
- **不再写死模型列表**：通过 `GET /api/catalog?format=text` 或 `./scripts/tako-catalog.sh` 实时获取最新模型（含 `doubao-seedream-5.5`、`wan2.6-t2i`、`doubao-seedance-2.0`、`happywan-prime` 等）、人民币价格、参数提示和模型广场直达链接。
- 另有 [`tako-image.sh`](scripts/tako-image.sh)、[`tako-video.sh`](scripts/tako-video.sh)、[`tako-audio.sh`](scripts/tako-audio.sh)、[`tako-consult.sh`](scripts/tako-consult.sh) 作为可选便利封装（若环境已装 Python 3，可自动解码 `b64_json` 或自动轮询视频状态）。

## 能力总览

| 能力 | 典型模型与接口 | Pure `curl` 入口 | 脚本 / 指南 |
| --- | --- | --- | --- |
| 🔎 动态目录 & 模型广场 | `GET /api/catalog?format=text` + `GET /v1/models` | 直接 `curl -fsS` 查能力、搜索或查单模型详情，附带模型广场直达链接 | [`tako-catalog.sh`](scripts/tako-catalog.sh) · [目录与模型广场](references/catalog.md) |
| 🎨 生图与改图 | `gpt-image-2.6-sunburst`、`gpt-image-2.6-flare`、`doubao-seedream-5.5`、`wan2.6-t2i`、`nano-banana-2.1` | `POST /v1/images/generations` & `POST /v1/images/edits`（多图参考、透明底、PNG Mask） | [`tako-image.sh`](scripts/tako-image.sh) · [图片指南](references/images.md) |
| 🎬 视频生成与编辑 | `doubao-seedance-2.0` 系、`happywan(-prime)`、`grok-imagine-video-1.5`、`omni-1.2-flash` | `POST /v1/videos/generations` (`/edits`, `/extensions`) + 轮询下载 MP4 | [`tako-video.sh`](scripts/tako-video.sh) · [视频指南](references/video.md) |
| 🎙️ 冰糖语音、克隆与音乐 | `mimo-v2.5-tts`（默认「冰糖」）、`-instruct`、`-voiceclone`、`speech_asr`、`lyria-3.5` | `POST /v1/audio/speech`、`/v1/audio/transcriptions`、`/v1/flow/music/generations` | [`tako-audio.sh`](scripts/tako-audio.sh) · [语音与音乐指南](references/audio.md) |
| 🌐 实时联网溯源 | `POST /v1/search`（`groq` / `grok` / `grok_x`） | `POST /v1/search` 返回结构化摘要与可引用 `results[].url` | [`tako-search.sh`](scripts/tako-search.sh) · [搜索指南](references/search.md) |
| 🧠 外脑会诊与结构化决策 | `gpt-6.2-sol`（`/v1/chat/completions`）+ `jev-latest` / `clef`（`/v1/systemone`） | 标准 chat completions 与 Choice/Score/Noul 结构化判别 | [`tako-consult.sh`](scripts/tako-consult.sh) · [`tako-systemone.sh`](scripts/tako-systemone.sh) |

## 安装

通过 Skills CLI 安装（推荐）：

```bash
npx skills add tako-dev/tako-skill
```

或直接克隆仓库（只用原生 `curl` 和 `bash` 即可工作，不需要安装 Node / Python SDK）：

```bash
git clone https://github.com/tako-dev/tako-skill.git
cd tako-skill
```

配置 Key（从 [Tako 控制台](https://tako.shiroha.tech) 的「密钥管理」复制完整值）：

```bash
export TAKO_BASE_URL="https://tako.shiroha.tech"
export TAKO_API_KEY="你的完整_Tako_API_Key"
```

## 快速上手示例（纯 `curl`，零依赖）

```bash
# 0. 动态获取全站能力总览、最新模型价格与模型广场入口（免 Key 即可查询）
curl -fsS "$TAKO_BASE_URL/api/catalog?format=text"
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=image&format=text"
curl -fsS "$TAKO_BASE_URL/api/catalog?model=doubao-seedream-5.5&format=text"
# 或使用纯 Bash 脚本：./scripts/tako-catalog.sh summary / plaza image

# 1. Seedream 5.5 透明底 2K 出图
curl -fsS "$TAKO_BASE_URL/v1/images/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"doubao-seedream-5.5","prompt":"哑光陶瓷茶壶产品摄影，柔和晨光","size":"2K","background":"transparent","output_format":"png","watermark":false}'

# 2. Seedance 2.0 Fast 提交视频任务（随后 GET /v1/videos/{id} 轮询）
curl -fsS "$TAKO_BASE_URL/v1/videos/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"doubao-seedance-2.0-fast","prompt":"晨雾轻拂湖畔木屋，阳光穿过松林","duration":5,"resolution":"720p","aspect_ratio":"16:9"}'

# 3. 冰糖默认配音直出 MP3
curl -fsS "$TAKO_BASE_URL/v1/audio/speech" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"mimo-v2.5-tts","input":"你好，我是冰糖，很高兴帮你完成这段配音。","voice":"冰糖","response_format":"mp3"}' \
  -o output/bingtang.mp3

# 4. 实时联网搜索（或使用纯 Bash 脚本 ./scripts/tako-search.sh）
curl -fsS "$TAKO_BASE_URL/v1/search" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"query":"capital of Japan","count":5}'
```

更多用法见 [命令示例合集](examples/calls.md) 与 [排错指南](docs/troubleshooting.md)。

## 版权与开源协议

本仓库包含助手脚本与公开调用指南，不收集或提交任何个人凭证。遵循 [MIT License](LICENSE)。
