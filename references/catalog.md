# 01 — 动态模型目录与模型广场（Pure `curl` + Catalog API）

Tako 会持续上线新模型并调整价格。**不要硬背静态文档里的模型名或单价**，也**不要求用户安装 Node 或 Python** —— 任何客户端或助手只需一条纯 HTTP `curl` 调用 `GET $TAKO_BASE_URL/api/catalog`，即可从线上公开目录实时获取：

- 最新全部模型与**开放式能力注册表**（`capabilities[]`：`image` / `video` / `music` / `tts` / `asr` / `search` / `systemone` / `router` / `chat` 以及未来任意新能力）与细分 `capability_tags[]`（如 `video.first_last_frame`、`video.audio_sync`、`video.multi_reference`）
- 结构化多模态输入/输出（`input_modalities` / `output_modalities`）、有效上下文窗口（`effective_context_window` / `context_window`）与细分媒体规格矩阵（`media_spec`：模式/首尾帧约束/时长档位/分辨率/画幅/参考图上限/默认音色）
- 中文模型简介与能力标签
- 服务端实时换算的人民币参考价（`¥1 = 3 内部$`）、低于官价模型的官方折扣对比（如 `doubao-seedance-2.0-mini` 官方 4.4 折、`-fast` 5 折、`2.0` 7.5 折）及关键请求参数提示
- 实时启用的搜索来源列表（`search_providers`，如 `tencent`、`aws`、`deepseek`、`google`、`grok`、`grok_x` 等）
- 每个模型对应的**模型广场直达链接**及可直接复制执行的纯 `curl` 示例

## 1. 纯 HTTP `curl` 动态发现（零依赖）

```bash
BASE="${TAKO_BASE_URL:-https://tako.shiroha.tech}"

# 1) 全站 8 大能力总览 + 模型广场 / 帕累托 / 榜单 / 游乐场链接 + 最新代表模型（免 Key）
curl -fsS "$BASE/api/catalog?format=text"

# 2) 按能力查看全量在线模型、人民币价格、参数提示与模型广场链接
curl -fsS "$BASE/api/catalog?capability=image&format=text"
curl -fsS "$BASE/api/catalog?capability=video&format=text"
curl -fsS "$BASE/api/catalog?capability=music&format=text"

# 3) 按关键词搜索任意模型
curl -fsS "$BASE/api/catalog?q=seedream&format=text"
curl -fsS "$BASE/api/catalog?q=happywan&format=text"

# 4) 查询单个模型的完整档案、模型广场直达链接与纯 curl 调用示例
curl -fsS "$BASE/api/catalog?model=doubao-seedream-5.5&format=text"
curl -fsS "$BASE/api/catalog?model=doubao-seedance-2.0&format=text"

# 5) 获取结构化 JSON（默认不带 format=text 即返回 JSON；也可加 &limit=10）
curl -fsS "$BASE/api/catalog?capability=image"

# 6) 查询当前 API Key 授权可用的完整个人目录（含媒体、System One、个人折扣与客户端预设，需要 TAKO_API_KEY）
curl -fsS -H "Authorization: Bearer $TAKO_API_KEY" "$BASE/api/catalog/me"
# 或标准 OpenAI 协议模型列表：
curl -fsS -H "Authorization: Bearer $TAKO_API_KEY" "$BASE/v1/models"
```

### Query 参数说明

| 参数 | 含义 | 示例 |
| --- | --- | --- |
| `format` | 输出格式：`json`（默认）或 `text` / `md`（也支持请求头 `Accept: text/plain`） | `?format=text` |
| `capability` / `cap` | 按能力筛选：`image` \| `video` \| `music` \| `tts` \| `asr` \| `search` \| `systemone` \| `chat` | `?capability=video&format=text` |
| `q` | 对模型 ID、厂商、简介、标签做不区分大小写子串搜索 | `?q=seedance&format=text` |
| `model` | 精确匹配单个模型详情；不存在时返回 HTTP `404` | `?model=doubao-seedream-5.5&format=text` |
| `limit` | 限制列表返回条数（正整数） | `?capability=chat&limit=10&format=text` |

## 2. 纯 Bash 包装脚本（`tako-catalog.sh`，零 Python/Node）

`scripts/tako-catalog.sh` 内部完全使用 `bash` + `curl` 实现（仅当请求更老版本且无 `/api/catalog` 的旧网关时，才可选回退 `tako_catalog.py`）：

```bash
./scripts/tako-catalog.sh summary
./scripts/tako-catalog.sh list --capability image
./scripts/tako-catalog.sh list --search seedance --limit 5
./scripts/tako-catalog.sh info doubao-seedream-5.5
./scripts/tako-catalog.sh list --mine                  # 直接调 GET /v1/models
./scripts/tako-catalog.sh plaza                          # 打印模型广场及站点全部入口
./scripts/tako-catalog.sh plaza image                    # 生成能力筛选链接 /pricing?caps=image
./scripts/tako-catalog.sh plaza doubao-seedream-5.5      # 生成单模型广场直达链接
```

## 3. 模型广场与站点核心链接

| 站点入口 | URL 模式 | 说明 |
| --- | --- | --- |
| **模型广场（总览）** | `https://tako.shiroha.tech/pricing` | 卡片/表格对比全站模型、中文介绍、按量/按次人民币单价 |
| **按能力筛选** | `/pricing?caps=image` · `/pricing?caps=video` · `/pricing?caps=audio` · `/pricing?caps=chat` | 直达对应能力分类列表 |
| **按关键词搜索** | `/pricing?q=<关键词>` | 检索模型家族或能力标签 |
| **单模型详情页** | `/pricing/<model_id>` | 查看完整动态计费阶梯、端点与适用分组 |
| **帕累托前沿** | `/pricing/pareto` | 性价比与性能边界分析 |
| **模型榜单** | `/rankings` | 平台热门与高频调用排行 |
| **在线游乐场** | `/playground` | 在线可视调试平台 |
| **官方文档 / Switch** | `/docs` · `/tako-switch` | 文档中心与桌面 MCP 一键接入 |

## 4. 8 大能力分类速查

| 分类 (`capability`) | 说明 | 纯 `curl` 主端点 | 模型广场筛选 |
| --- | --- | --- | --- |
| `image` | 图像生成、多参考图编辑与 Mask 重绘 | `POST /v1/images/generations`, `/v1/images/edits` | `/pricing?caps=image` |
| `video` | 文生视频、首尾帧、多参考图与音画同步 | `POST /v1/videos/generations`, `/edits`, `/extensions` | `/pricing?caps=video` |
| `music` | AI 音乐创作、翻唱、续写与分轨 | `POST /v1/flow/music/generations` | `/pricing?q=lyria` |
| `tts` | 语音合成、情绪指令与声音克隆 | `POST /v1/audio/speech` | `/pricing?caps=audio` |
| `asr` | 多语种语音转写 | `POST /v1/audio/transcriptions` | `/pricing?caps=audio` |
| `search` | 实时联网搜索与引用来源 | `POST /v1/search` | `/pricing?q=web_search` |
| `systemone` | Choice / Score / Noul 结构化决策 | `POST /v1/systemone` | `/pricing?q=jev` |
| `chat` | 对话、编码、视觉理解与深度推理 | `POST /v1/chat/completions` | `/pricing?caps=chat` |

## 5. 隐私与安全设计

`/api/catalog` 为公开脱敏目录，仅暴露模型公开字段、简介、能力分类、人民币费率汇总与模型广场链接，**严禁也不包含任何内部渠道名、渠道 ID、内部插件密钥或上游品牌标识**。
