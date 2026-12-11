# 冰糖语音合成、声音克隆与语音转写

用同一把 Tako 用户 API Key，可以通过 Speech API 完成**冰糖默认配音**、**情绪/语速/口吻指令控制**、**零样本声音克隆**以及**高精度语音转写（ASR）**。音频请求会消耗账户或订阅额度，费用以模型广场与用量日志为准。

[返回首页](../README.md) · [快速开始](../docs/getting-started.md) · [外脑会诊](consult.md) · [常见问题](../docs/troubleshooting.md)

## 模型与能力一览

| 能力 | 模型 | 端点 | Helper 子命令 / 关键参数 |
| --- | --- | --- | --- |
| 冰糖默认配音（TTS） | `mimo-v2.5-tts` | `POST /v1/audio/speech` | `tako-audio.sh tts "<text>"`（默认 `voice="冰糖"`、`--format mp3`） |
| 情绪 / 语速 / 口吻控制 | `mimo-v2.5-tts-instruct` | `POST /v1/audio/speech` | 传 `--instructions` 且未显式指定 `--model` 时自动切换 |
| 零样本声音克隆 | `mimo-v2.5-tts-voiceclone` | `POST /v1/audio/speech` | 传 `--voice-sample <file>`（≤ 10 MiB）且未显式指定 `--model` 时自动切换 |
| 语音转写（ASR） | `speech_asr` | `POST /v1/audio/transcriptions` | `tako-audio.sh asr <audio_file>`（可选 `--language`、`--prompt`） |
| 音乐生成与编辑（创作 / 翻唱 / 续写 / 局部重绘 / 四轨分离） | `lyria-3.5` | `POST /v1/flow/music/generations` / `POST /v1/responses` | `tako-audio.sh music "<prompt>"`（支持 `--mode generate\|cover\|extend\|replace\|split_stems`、`--reference-audio`、`--source-clip-id`、`--strength`、`--extend-seconds`、`--region`、`--save-stems-dir`） |

> 显式传入 `--model` 时，helper 始终尊重用户选择，不会静默替换模型。

## 冰糖真声实景试听（3 段真实 `mimo-v2.5-tts` 输出）

仓库 [`assets/audio/`](../assets/audio/) 收录了 3 段由 Tako `mimo-v2.5-tts` 实际生成的冰糖语音资产（与 [Tako Switch](https://tako.shiroha.tech/tako-switch) 内置实景剧场同源），可直接点击本地试听或用下面命令复现同类配音：

| 风格 | 试听音频 | 对应台词 | 可运行命令 |
| --- | --- | --- | --- |
| 🌤 温柔叙述 | [voice-bingtang-warm.mp3](../assets/audio/voice-bingtang-warm.mp3) | “在 Tako Switch 一键挂载之后，不管是写方案、做产品原型，还是给视频配一段有温度的旁白，一句话就能直接合成出来。” |见下方「1. 冰糖默认配音」 |
| ⚡ 灵动解说 | [voice-bingtang-lively.mp3](../assets/audio/voice-bingtang-lively.mp3) | “嗨！现在的演示已经不是冷冰冰的参数表啦，你可以直接左右拖动改图滑块，或者改一句词，马上体验现场真跑的效果！” | 见下方「2. 情绪与口吻指令控制」 |
| 🌙 深夜电台 | [voice-bingtang-radio.mp3](../assets/audio/voice-bingtang-radio.mp3) | “深夜改完最后一行代码，窗外正下着细雨。把繁琐的配置留给本地网关，把专注留给你真正想创造的作品。” | 见下方「2. 情绪与口吻指令控制」 |

## 调用方式：纯 HTTP `curl` 直连 或 `tako-audio.sh`

先动态查看语音/音乐模型与最新人民币价格（模型广场：https://tako.shiroha.tech/pricing?caps=audio ）：

```bash
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=tts&format=text"
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=music&format=text"
```

**零依赖方式（纯 `curl`，无需 Python / Node）**：

```bash
# 冰糖默认配音直出 MP3
curl -fsS "$TAKO_BASE_URL/v1/audio/speech" \
  -H "Authorization: Bearer $TAKO_API_KEY" -H "Content-Type: application/json" \
  -d '{"model":"mimo-v2.5-tts","input":"在 Tako Switch 一键挂载之后，一句话就能合成有温度的旁白。","voice":"冰糖","response_format":"mp3"}' \
  -o output/bingtang-warm.mp3

# ASR 语音转写
curl -fsS "$TAKO_BASE_URL/v1/audio/transcriptions" \
  -H "Authorization: Bearer $TAKO_API_KEY" -F "model=speech_asr" -F "file=@output/bingtang-warm.mp3"
```

**可选便利脚本（若已装 Python 3，提供指令模式自动切换、声音克隆编码与 Lyria 分轨下载）**：

### 1. 冰糖默认配音（`mimo-v2.5-tts`）

```bash
./scripts/tako-audio.sh tts \
  "在 Tako Switch 一键挂载之后，不管是写方案、做产品原型，还是给视频配一段有温度的旁白，一句话就能直接合成出来。" \
  --save-audio output/bingtang-warm.mp3 \
  --out output/bingtang-warm.json
```

- 默认参数：`--model mimo-v2.5-tts`、`--voice 冰糖`、`--format mp3`。
- `--save-audio` 必填且**拒绝覆盖已有文件**；helper 会校验 HTTP 2xx、非空字节且不是 `{` 开头的 JSON 错误响应后再原子落盘。
- `--out` 可选保存元数据 JSON，记录 `saved_path`、`model`、`voice`、`response_format`、`bytes` 以及响应头 `x-speech-final-text-preview`。

### 2. 情绪、语速与口吻控制（`mimo-v2.5-tts-instruct`）

传入 `--instructions` 且未显式传 `--model` 时，helper 自动切换到 `mimo-v2.5-tts-instruct`；支持 `--format mp3|wav|opus` 与可选 `--speed`：

```bash
# ⚡ 灵动解说风格
./scripts/tako-audio.sh tts \
  "嗨！现在的演示已经不是冷冰冰的参数表啦，你可以直接左右拖动改图滑块，或者改一句词，马上体验现场真跑的效果！" \
  --instructions "轻快活泼的年轻女声解说，节奏明快、有互动感" \
  --format mp3 \
  --save-audio output/bingtang-lively.mp3

# 🌙 深夜电台风格（WAV 无损输出 + 稍慢语速）
./scripts/tako-audio.sh tts \
  "深夜改完最后一行代码，窗外正下着细雨。把繁琐的配置留给本地网关，把专注留给你真正想创造的作品。" \
  --instructions "深夜电台旁白，声音沉静温暖，语速略慢，带轻微气声停顿" \
  --format wav --speed 0.92 \
  --save-audio output/bingtang-radio.wav \
  --out output/bingtang-radio.json
```

### 3. 零样本声音克隆（`mimo-v2.5-tts-voiceclone`）

传入本地参考音频 `--voice-sample`（支持 `.mp3` / `.wav` / `.opus` / `.m4a` / `.flac` 等常见格式，文件大小不得超过 `10485760` 字节 = 10 MiB）且未显式指定 `--model` 时，helper 自动切换到 `mimo-v2.5-tts-voiceclone`，并将参考音频编码为 `data:<audio-mime>;base64,...` 写入请求体 `voice` 字段：

```bash
./scripts/tako-audio.sh tts \
  "欢迎来到本周的技术更新速递，今天我们来看看跨模型外脑会诊的实战案例。" \
  --voice-sample assets/audio/voice-bingtang-warm.mp3 \
  --format mp3 \
  --save-audio output/cloned-briefing.mp3 \
  --out output/cloned-briefing.json
```

> 请仅使用获得明确授权的说话人样本进行声音克隆。

### 4. 语音转写 ASR（`speech_asr`）

使用 `asr` 子命令上传本地音频文件到 `POST /v1/audio/transcriptions`（multipart 表单），输出识别出的 `text` 字段；可选 `--language`、`--prompt` 与 `--out` 保存完整响应 JSON：

```bash
./scripts/tako-audio.sh asr assets/audio/voice-bingtang-warm.mp3 \
  --language zh \
  --prompt "Tako Switch, MCP" \
  --out output/asr-warm.json
```

### 5. 音乐生成（Google Flow `lyria-3.5`）

使用 `music` 子命令通过 `POST /v1/flow/music/generations` 生成完整歌曲或纯音乐（固定按首计费 `$0.05/首`），自动轮询 `GET /v1/flow/tasks/{task_id}` 并拉取音频、无损 WAV 与封面图：

```bash
# 人声歌曲（不传 --lyrics 时自动作词并演唱；--format both 同时产出 M4A 与无损 WAV）
./scripts/tako-audio.sh music \
  "Warm acoustic indie folk song about watching sunrise with coffee, clear vocals, 108 bpm" \
  --title "First Light" --bpm 108 --format both \
  --out output/first-light.json \
  --save-audio output/first-light.m4a \
  --save-wav output/first-light.wav \
  --save-cover output/first-light-cover.jpg

# 纯音乐模式（--instrumental 互斥于 --lyrics/--lyrics-file）
./scripts/tako-audio.sh music \
  "Minimalist ambient lo-fi piano for late-night study, 86 bpm" \
  --instrumental --length 60 --save-audio output/study.m4a

# 参考音频翻唱改编（--mode cover；也可用 --source-clip-id 复用上一首 clip_id 免重传）
./scripts/tako-audio.sh music \
  "Acoustic jazz-pop remix with warm upright bass and brushed drums" \
  --mode cover --reference-audio output/first-light.m4a \
  --strength 0.65 --auto-remove-vocals \
  --out output/cover.json --save-audio output/cover.m4a

# 音乐续写（--mode extend）与区间局部重绘（--mode replace，--region START:END 可重复）
./scripts/tako-audio.sh music "Epic orchestral outro build-up" \
  --mode extend --source-clip-id <clip_id> --extend-seconds 30 \
  --save-audio output/extended.m4a

./scripts/tako-audio.sh music "Switch chorus to electric guitar solo" \
  --mode replace --source-clip-id <clip_id> --region 42:58 \
  --save-audio output/replaced.m4a

# 四轨分离（--mode split_stems：分离 vocals / drums / bass / other 到指定目录）
./scripts/tako-audio.sh music \
  --mode split_stems --source-clip-id <clip_id> \
  --save-stems-dir output/stems

# 若轮询超时，使用已落盘的任务 JSON 断点续查/下载，绝不重复发起付费任务
./scripts/tako-audio.sh music-status --task-json output/first-light.json \
  --save-audio output/first-light.m4a --save-cover output/first-light-cover.jpg
```

- 参数边界：`--bpm` 为 `40..240`、`--length` 为 `10..300` 秒、`--strength` 为 `0.01..1.0`、`--extend-seconds` 为 `5..180` 秒、`--extend-from` 为 `>= 0`、`--reference-audio` 本地文件不超过 `40 MiB`、`--format` 为 `m4a|wav|both`（默认 `m4a`）；默认自动生成封面图（`split_stems` 自动关闭，或传 `--no-cover` 关闭）。
- 也支持直接调用 `POST /v1/responses`（`model: "lyria-3.5"`，`stream: true/false`，额外参数放在 `metadata` 中），返回 `<audio controls src="...">` 签名直链、封面与歌词。

## 直接调用 API

### TTS (`POST /v1/audio/speech`)

```bash
curl --fail-with-body -sS --max-time 120 "$TAKO_BASE_URL/v1/audio/speech" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  --output output/bingtang.mp3 \
  -d '{
    "model": "mimo-v2.5-tts",
    "input": "你好，这是来自 Tako Speech API 的冰糖配音。",
    "voice": "冰糖",
    "response_format": "mp3"
  }'
```

### ASR (`POST /v1/audio/transcriptions`)

```bash
curl --fail-with-body -sS --max-time 120 "$TAKO_BASE_URL/v1/audio/transcriptions" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -F "model=speech_asr" \
  -F "language=zh" \
  -F "file=@./assets/audio/voice-bingtang-warm.mp3"
```

## 交付与恢复规则

- TTS 仅在得到非空、非 JSON 错误且校验通过的本地音频文件后才算交付完成；不要直接覆盖已有音频或元数据文件。
- 收到 HTTP 非 2xx 或 JSON 错误响应时，helper 会直接报错并保持目标路径干净，不会写入坏文件。
- 语音请求不自动重试；若超时或怀疑重复计费，先运行 `./scripts/tako-usage.sh token` 检查当前 Key 额度与消费记录。
