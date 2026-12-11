# Tako Skill

用同一把 Tako 用户 API Key，为你的 AI 助手解锁 **动态模型发现与全栈多模态超能力**：实时模型与人民币价格目录、生图与多图/Mask 精修、视频生成与编辑、冰糖语音与声音克隆、AI 音乐创作、实时联网溯源，以及跨模型外脑会诊与结构化决策。

[快速开始](docs/getting-started.md) · [动态模型目录](references/catalog.md) · [图片与提示词](references/images.md) · [视频生成](references/video.md) · [冰糖语音与音乐](references/audio.md) · [网页搜索](references/search.md) · [外脑会诊](references/consult.md) · [System One](references/systemone.md) · [用量与额度](references/usage.md) · [Tako 控制台](https://tako.shiroha.tech)

> **桌面客户端用户推荐**：如果你在用 **Claude Desktop**、**Codex Desktop** 或 **Google Antigravity**，可直接使用 [Tako Switch](https://tako.shiroha.tech/tako-switch) 一键挂载内置 **6 合 1 超级 MCP**（集成搜图影音脑 + 实时额度），免去手动配置命令行与环境变量。

## 五大超能力 + 动态模型目录

**不再写死模型列表**：Tako 上线任何新模型、调整说明或价格后，助手可直接运行 `./scripts/tako-catalog.sh` 走公开接口实时获取全站模型、中文介绍、计费参数 Schema 与人民币参考价（传 `--mine` 按当前 `TAKO_API_KEY` 权限过滤）。

| 能力 | 典型模型与动态入口 | 你可以这样用 | Helper / 指南 |
| --- | --- | --- | --- |
| 🔎 实时模型目录 | 公开走 `GET /api/catalog`（自动回退 `/api/pricing`）+ `GET /v1/models` | 按 `image`/`video`/`music`/`tts`/`asr`/`search`/`systemone`/`chat` 动态查模型、中文介绍、参数和人民币单价 | [`tako-catalog.sh`](scripts/tako-catalog.sh) · [目录指南](references/catalog.md) |
| 🎨 生图与改图 | `doubao-seedream-5.5`、`wan2.6-t2i`、`gpt-image-2`、`gpt-image-2.5-sunburst/flare`、`nano-banana-2.1`、`gemini-3.1-flash-image`、`grok-imagine-image-quality`（实时查最新） | 文生图、可重复 `--image` 多图融合（Seedream 5.5 最多 10 图）、`--background transparent` 透明底 PNG、PNG `--mask` 局部重绘、`--models` 并行对比 | [`tako-image.sh`](scripts/tako-image.sh) · [图片指南](references/images.md) |
| 🎬 视频生成与编辑 | `doubao-seedance-2.0` 系、`happywan(-prime)`、`grok-imagine-video-1.5`、`omni-1.2-flash`（实时查最新） | 文生视频、图生视频、首尾帧插值（`--last-frame`）、多参考图角色一致（`--ref-image`）、音画同步长视频、MP4 编辑与无缝续写 | [`tako-video.sh`](scripts/tako-video.sh) · [视频指南](references/video.md) |
| 🎙️ 冰糖语音、克隆与音乐 | `mimo-v2.5-tts`（默认「冰糖」）、`-instruct`、`-voiceclone`、`speech_asr`、`lyria-3.5` | 一句话冰糖配音、情绪/语速指令控制、≤10MB 零样本克隆、多语种 ASR 转写、Lyria 3.5 成曲/翻唱/续写/四轨分离 | [`tako-audio.sh`](scripts/tako-audio.sh) · [语音与音乐指南](references/audio.md) |
| 🌐 实时联网溯源 | `POST /v1/search`（`groq` / `grok` / `grok_x`） | 检索最新技术资料、产品文档与实时动态，返回结构化摘要与真实可引用 `results[].url` | [`tako-search.sh`](scripts/tako-search.sh) · [搜索指南](references/search.md) |
| 🧠 外脑会诊与结构化决策 | 深度会诊 `gpt-6.2-sol`（`/v1/chat/completions`）+ 结构化判别 `jev-latest` / `clef`（`/v1/systemone`） | 跨模型架构/代码挑刺会诊（挑战盲点与并发竞态）；Choice/Score/Noul 确定性机器判决（含视觉评审） | [`tako-consult.sh`](scripts/tako-consult.sh) · [`tako-systemone.sh`](scripts/tako-systemone.sh) |

## 安装

最省事的方式：

```bash
npx skills add tako-dev/tako-skill
```

也支持直接克隆仓库（只用 Python 3 标准库与 `curl`，无需装 SDK）：

```bash
git clone https://github.com/tako-dev/tako-skill.git
cd tako-skill
```

配置 Key（从 [Tako 控制台](https://tako.shiroha.tech) 的「密钥管理」复制完整值）：

```bash
export TAKO_BASE_URL="https://tako.shiroha.tech"
export TAKO_API_KEY="你的完整_Tako_API_Key"
```

## 快速上手示例

```bash
# 0. 动态查看全站能力与最新模型价格（免 Key 即可查询）
./scripts/tako-catalog.sh summary
./scripts/tako-catalog.sh list --capability image
./scripts/tako-catalog.sh info doubao-seedream-5.5

# 1. Seedream 5.5 透明底 2K 出图 & 多参考图融合编辑
./scripts/tako-image.sh generate "哑光陶瓷茶壶产品摄影，柔和晨光" \
  --model doubao-seedream-5.5 --size 2K --background transparent --output-format png \
  --no-watermark --save-image output/teapot.png

./scripts/tako-image.sh edit "将 @image1 茶杯融入 @image2 清晨木桌光影中" \
  --image input/mug.webp --image input/cabin.webp \
  --model doubao-seedream-5.5 --save-image output/composite.png

# 2. Seedance 2.0 / Happywan 首尾帧与音画同步视频
./scripts/tako-video.sh generate "晨雾轻拂湖畔木屋，阳光穿过松林" \
  --model doubao-seedance-2.0-fast --duration 5 --resolution 720p \
  --out output/video-task.json --save-video output/cabin.mp4

# 3. 冰糖情绪语音与 Lyria 3.5 音乐
./scripts/tako-audio.sh tts "你好，我是冰糖，很高兴帮你完成这段配音。" \
  --save-audio output/bingtang.mp3
./scripts/tako-audio.sh music "Warm acoustic indie folk, clear vocals, 108 bpm" \
  --out output/song.json --save-audio output/song.m4a
```

更多用法见 [命令示例合集](examples/calls.md) 与 [排错指南](docs/troubleshooting.md)。

## 版权与开源协议

本仓库包含助手脚本与公开调用指南，不收集或提交任何个人凭证。遵循 [MIT License](LICENSE)。
