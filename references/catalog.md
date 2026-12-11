# 01 — 动态发现模型、介绍与实时价格（Catalog）

Tako 会持续上线新模型并调整价格。**不要硬背静态文档里的模型名或单价**——选型、查看某个模型支不支持某个参数、或向用户介绍可用能力时，直接调用 `scripts/tako-catalog.sh` 从线上公开目录接口实时获取。

## 数据源与隐私设计

- **主数据源**：`GET $TAKO_BASE_URL/api/catalog`（公开免鉴权，仅返回公开模型、中文介绍、能力分类、支持端点、可用分组、计费参数 Schema 与参考费率，不包含任何内部上游或渠道信息）。
- **自动回退**：若目标网关尚未提供 `/api/catalog`，helper 会自动回退请求 `GET $TAKO_BASE_URL/api/pricing`，并在客户端剥离无关内部字段后统一格式化输出。
- **个人权限过滤（`--mine`）**：传入 `--mine` 时（需要配置 `TAKO_API_KEY`），额外请求 `GET $TAKO_BASE_URL/v1/models`，只展示当前 Key 有权限调用的模型。（注意：`jev-latest` / `clef` 等 System One 决策模型通常不在 `/v1/models` 列表中。）
- **本地缓存**：目录响应默认在本地缓存 5 分钟（`${XDG_CACHE_HOME:-~/.cache}/tako-skill/`），传入 `--refresh` 可强制立即拉取最新清单。

## 常用命令

```bash
# 1) 全站 8 大能力总览（模型数量、对应脚本与最新代表模型）
./scripts/tako-catalog.sh summary

# 2) 按能力查看所有在线模型、中文介绍、计费参数 Schema 与实时人民币单价
./scripts/tako-catalog.sh list --capability image
./scripts/tako-catalog.sh list --capability video
./scripts/tako-catalog.sh list --capability music

# 3) 按关键词搜索任意模型
./scripts/tako-catalog.sh list --query seedream
./scripts/tako-catalog.sh list --query happywan

# 4) 只列出当前 TAKO_API_KEY 有权调用的模型
./scripts/tako-catalog.sh list --capability image --mine

# 5) 查看单个模型的完整档案与开箱即用命令
./scripts/tako-catalog.sh info doubao-seedream-5.5
./scripts/tako-catalog.sh info doubao-seedance-2.0
./scripts/tako-catalog.sh info happywan-prime

# 6) 给程序或 Agent 读取的结构化 JSON
./scripts/tako-catalog.sh list --capability video --json --refresh
```

## 8 大能力分类

| 分类 (`--capability`) | 说明 | 对应脚本 / 接口 |
| --- | --- | --- |
| `image` | 图像生成、多参考图编辑与 Mask 重绘 | `scripts/tako-image.sh` |
| `video` | 文生视频、首尾帧、多参考图与音画同步 | `scripts/tako-video.sh` |
| `music` | AI 音乐创作、翻唱、续写与分轨 | `scripts/tako-audio.sh music` |
| `tts` | 语音合成、情绪指令与声音克隆 | `scripts/tako-audio.sh tts` |
| `asr` | 多语种语音转写 | `scripts/tako-audio.sh asr` |
| `search` | 实时联网搜索与引用来源 | `scripts/tako-search.sh` |
| `systemone` | Choice / Score / Noul 结构化决策 | `scripts/tako-systemone.sh` |
| `chat` | 对话、编码、视觉理解与深度推理 | `scripts/tako-consult.sh` / `/v1/chat/completions` |
