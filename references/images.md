# 07 — 图片生成与改图

用同一把 Tako 用户 API Key，可以生成新图片，也可以上传参考图要求修改。第一次使用建议选择默认的 `gpt-image-2.6-sunburst`，先生成一张图片，再试改图；想做风格对比时，可以用 `--models` 一次并行出 2–3 张。图片请求会消耗账户或订阅额度。

也可以直接打开 [Tako 游乐场](https://tako.shiroha.tech/playground)，切换到图片页，点击样例填入模型和完整提示词。改图样例会自动载入原图，生图样例会清除先前的参考图；可以继续修改提示词，点击“生成”才发起计费请求。模型不可用时，请选择有相应模型权限的分组。

## 准备 API Key

登录 [Tako 控制台](https://tako.shiroha.tech)，在密钥管理中创建用户 API Key。复制完整值，不要自行更换前缀。Key 的分组、模型权限和额度必须允许调用你选择的模型。

在运行命令的终端设置：

```bash
export TAKO_BASE_URL="https://tako.shiroha.tech"
# 在本机安全设置 TAKO_API_KEY；不要把真实 Key 发到聊天或提交到 Git。
```

所有示例使用 `Authorization: Bearer $TAKO_API_KEY`。这是 Tako 用户 Key，不是 OpenAI、Google 或 xAI 的官方 Key。使用 OpenAI SDK 时 `base_url` 带 `/v1`；下面 curl 和 helper 的 `TAKO_BASE_URL` 使用根域名。

## 选择模型和接口

在挑选模型或查看实时价格与可用分组前，建议直接用纯 `curl` 或 `tako-catalog.sh` 从公开目录实时拉取（无需 Python/Node）：

```bash
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=image&format=text"
# 或纯 Bash 脚本：./scripts/tako-catalog.sh list --capability image
```

在线浏览模型广场（[全部模型](https://tako.shiroha.tech/pricing?caps=image) · [帕累托前沿](https://tako.shiroha.tech/pricing/pareto) · [游乐场](https://tako.shiroha.tech/playground)），以下为常见主力图像模型的能力对比，实际可用模型与实时人民币单价以线上目录为准：

| 模型 | 生成图片 | 改图与多图推荐入口 | 特色参数与返回值 |
| --- | --- | --- | --- |
| `doubao-seedream-5.5` | `/v1/images/generations` | `/v1/images/edits`，支持可重复 `--image`（最多 10 张参考图） | 支持 `1024x1024` / `1.5K` / `2K`（`2048x2048`）/ `4K`、`--background transparent` 透明底、`--output-format`、`--seed`、`--guidance-scale`、`--no-watermark` |
| `wan2.6-t2i` | `/v1/images/generations` | 不支持改图（纯文生图） | 支持中英文润色与 `1024x1024`、`1024x1792`、`1792x1024` 高清同步直出 |
| `gpt-image-2.6-sunburst` | `/v1/images/generations` | `/v1/images/edits`，multipart 上传参考图与可选 `--mask` | `data[].b64_json`，支持 `--quality`、`--background`（默认推荐） |
| `gpt-image-2.6-flare` | 同上 | 同上 | 同上 |
| `gpt-image-2.5-sunburst` | 同上 | 同上 | 同上 |
| `gpt-image-2` | 同上 | 同上 | 同上，支持透明通道 PNG `--mask` 局部涂抹重绘 |
| `gpt-image-2.5-flare` | 同上 | 同上 | 同上 |
| `nano-banana-2.1` | `/v1/images/generations`（或 `/v1/flow/images/generations`） | `/v1/images/edits`，JSON 或 multipart（最多 5 张参考图） | `data[].b64_json`，支持 `--aspect-ratio`、`--upscale 1k\|2k\|4k`、`--thinking low\|medium\|high`、`--n 1..4` |
| `gemini-3.1-flash-image` | Images API 或原生 `generateContent` | 原生 `generateContent` + `inlineData`（支持多图） | 原生为 `candidates[].content.parts[].inlineData` |
| `gemini-3-pro-image` | 同上 | 同上 | 同上 |
| `grok-imagine-image-quality` | `/v1/images/generations` | `/v1/images/edits`，JSON `images[].image_url`（最多 3 张参考图） | 请求 `response_format=b64_json` |

关于兼容修复与通道说明：
- `tako-20261002-1433` 版本的 Gemini Images 兼容改图曾存在参考图问题，从 `tako-20261004-1212` 起已修复并统一返回标准 `data[].b64_json`。
- Grok 当前上游 multipart 改图会忽略 `response_format`，使用 helper 时它会自动转走 JSON `images[]` 保证返回可解码图片（若同时传 `--mask` 则走 multipart）。
- 对尚未单独列出说明的新模型，可直接通过 `--extra-json '{"key":"value"}'` 透传模型专属字段，无需修改脚本。

## 调用方式：纯 HTTP `curl` 直连 或 `tako-image.sh`

**零依赖方式（纯 `curl`，无需 Python / Node）**：

```bash
# 1) 文生图（Seedream 5.5 2K 透明底 PNG）
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"doubao-seedream-5.5","prompt":"白色桌面上的红苹果，简洁摄影，无文字","size":"2K","background":"transparent","output_format":"png","watermark":false}'

# 2) 多参考图编辑（无需 Python，直接 multipart 上传）
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/edits" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -F "model=doubao-seedream-5.5" \
  -F "prompt=只把苹果改成绿色，保持位置、形状、桌面和光照不变" \
  -F "image[]=@output/apple.png"
```

**可选便利脚本（若本地已安装 Python 3，可自动解码 `b64_json` 与安全下载图片）**：

```bash
git clone https://github.com/tako-dev/tako-skill.git
cd tako-skill

# 生成一张图：JSON 保存在 response.json，图片保存在 output/apple.png
./scripts/tako-image.sh generate "白色桌面上的红苹果，简洁摄影，无文字" \
  --out response.json --save-image output/apple.png

# 修改现有图片；明确什么改变、什么保持不变
./scripts/tako-image.sh edit output/apple.png \
  "只把苹果改成绿色，保持位置、形状、桌面和光照不变" \
  --out edited-response.json --save-image output/green-apple.png

# Gemini 改图：helper 自动选择原生接口并编码参考图
./scripts/tako-image.sh edit output/apple.png \
  "只把苹果改成绿色，保留其余内容" \
  --model gemini-3.1-flash-image \
  --out gemini-response.json --save-image output/gemini-edit.png

# 进阶能力示例：Seedream 5.5 原生透明底 2K + Wan 2.6 + Mask 局部重绘
./scripts/tako-image.sh generate "极简陶瓷手冲壶静物，柔光，主图居中无背景杂物" \
  --model doubao-seedream-5.5 --size 2K --background transparent --output-format png \
  --no-watermark --seed 42108 --save-image output/teapot-transparent.png

./scripts/tako-image.sh generate "林间清晨木屋，薄雾湖面，自然光线" \
  --model wan2.6-t2i --size 1792x1024 --save-image output/wan-cabin.png

./scripts/tako-image.sh edit output/apple.png \
  "只把涂抹区域内的红苹果换成青梨，周围桌面光影保持不变" \
  --mask output/apple-mask.png --model gpt-image-2 --quality high \
  --save-image output/inpainted.png
```

`--out` 保存响应 JSON，`--save-image` 保存图片。实际扩展名根据图片字节自动选择：请求保存 `grok.png` 时，如果返回 JPEG，最终文件是 `grok.jpg`。多张图片按 `-1`、`-2` 编号。已有图片文件不会被覆盖。终端会输出最终文件路径。图片保存失败时保留成功响应；从响应恢复图片，不要重新付费生成。

只需更换 `--model` 就能切换上述模型。每次先用 `--n 1`；Gemini 一次只支持生成一张。GPT/Grok 的批量张数和其他高级参数需要按具体模型确认，不要从一个模型的成功推断到所有模型。

## 看效果：三个生图例子与一次改图

下面是 2026-10-04 经 Tako API 实际生成的结果，网页预览经过尺寸与体积压缩。每个例子保留所用模型和完整提示词；这些是用途示例，不能作为模型排名。同一提示词再次生成，结果可能不同。先按上面的步骤配置 Key、安装 helper，再复制命令运行。

### 产品摄影：温暖的陶瓷马克杯

适合商品概念图、品牌静物与电商素材。描述材质、光线和留白，比只写“一个杯子”更容易得到明确的视觉风格。

![产品摄影：温暖的陶瓷马克杯，由 gpt-image-2 经 Tako API 生成](../assets/images/ceramic-mug.webp)

模型：`gpt-image-2`。完整提示词与命令：

```bash
./scripts/tako-image.sh generate \
  "高端陶瓷产品摄影。一只造型简洁的珊瑚橙色陶瓷马克杯放在浅米色洞石台面上，旁边只有一枝细小的白色花，背景是温暖奶油色墙面。清晨侧光形成柔和长阴影，哑光釉面与天然石材纹理清晰，构图留白，杂志级静物摄影，方形画幅，无文字、无标志、无水印。" \
  --model gpt-image-2 --out ceramic-mug-response.json \
  --save-image output/ceramic-mug.png
```

### 改图对照：只改变杯子的颜色

左侧为原图，右侧为一次 `gpt-image-2` 改图：将珊瑚橙改成深青绿。杯子、花、台面和光照整体保留；细节可能随重绘发生变化，因此仍需打开结果检查。

![左侧珊瑚橙色原图，右侧深青绿色改图，场景和构图整体保留](../assets/images/ceramic-mug-comparison.webp)

可先用上一条命令生成自己的参考图，也可下载[示例参考图](../assets/images/ceramic-mug.webp)并在本机保存为 `input.webp`。下面直接使用下载的参考图：

```bash
./scripts/tako-image.sh edit input.webp \
  "只把陶瓷马克杯的珊瑚橙色改成深青绿色。保留杯子的造型、角度、位置、哑光釉面质感；保留洞石台面、白色花、墙面、构图、光照和阴影。不要增加任何物品、文字、标志或水印。" \
  --model gpt-image-2 --out mug-edit-response.json \
  --save-image output/teal-mug.png
```

可以把“杯子颜色”换成“背景颜色”或“材质”，同时明确必须保留的内容；每次修改都会发起新的付费请求。

### 3D 插画：云上的微缩花园

适合封面、灵感板与插画素材。把视角、材质和配色写清楚，帮助模型保持统一的视觉方向。

![3D 插画：云上的微缩花园，由 gpt-image-2.5-flare 经 Tako API 生成](../assets/images/floating-garden.webp)

模型：`gpt-image-2.5-flare`。完整提示词与命令：

```bash
./scripts/tako-image.sh generate \
  "一座漂浮在淡紫色云海中的微缩花园岛屿，岛上有白色圆顶小屋、蜿蜒石阶、温柔粉色花树与一条小瀑布。精致的等距视角 3D 插画，柔和黏土材质，薄荷绿、奶油白与淡紫色配色，午后漫射光，梦幻但简洁，主体完整居中，方形画幅，无文字、无标志、无水印。" \
  --model gpt-image-2.5-flare --out floating-garden-response.json \
  --save-image output/floating-garden.png
```

### 风景摄影：清晨的森林木屋

适合桌面壁纸、文章配图与场景概念。说明时间、天气和光线，控制画面的氛围。

![风景摄影：清晨的森林木屋，由 gpt-image-2.5-sunburst 经 Tako API 生成](../assets/images/forest-cabin.webp)

模型：`gpt-image-2.5-sunburst`。完整提示词与命令：

```bash
./scripts/tako-image.sh generate \
  "安静的北欧森林摄影：湖边一间小木屋，清晨薄雾轻覆水面，松树与木屋倒映在平静湖水里，一束温暖阳光从树梢穿过。自然真实的木纹与树叶细节，低饱和墨绿和琥珀色，电影感但不过度锐化，远景构图，方形画幅，无人物、无文字、无标志、无水印。" \
  --model gpt-image-2.5-sunburst --out forest-cabin-response.json \
  --save-image output/forest-cabin.png
```

## 多模型并行对比

默认只出一个模型。想做创意对比、又没指定唯一模型时，可以一次让多个模型并行出图，再横向挑选：

```bash
./scripts/tako-image.sh generate "白色桌面上的红苹果，简洁摄影，无文字" \
  --models gpt-image-2.6-sunburst,nano-banana-2.1 --save-image output/apple.png
```

- `--models` 接收 2–4 个模型（逗号分隔，自动去重）；`--model` 与 `--models` 互斥。
- 每个模型各发一次计费请求，彼此独立；某个模型失败不会影响其他模型的结果，也不会自动重试。
- 文件名自动带模型标识：上面会得到 `output/apple-gpt-image-2.6-sunburst.png` 与 `output/apple-nano-banana-2.1.png`，不会互相覆盖。
- 命令结束时输出一份汇总 JSON（`succeeded` / `failed` / `results`），逐项列出模型名、是否成功、保存路径或错误；全部失败时退出码非 0。
- 只用单个 `--model` 或都不传时，仍是原来的单图行为，默认走 `gpt-image-2.6-sunburst`。

MCP 的 `tako_generate_image` 同样支持 `models: ["gpt-image-2.6-sunburst", "nano-banana-2.1"]`（上限 4 个）。引导助手时先说清楚会并行出几张图，避免无谓消耗额度。

## 直接调用：生成图片

```bash
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/generations" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  --output response.json \
  -d '{"model":"gpt-image-2.6-sunburst","prompt":"白色桌面上的红苹果，无文字","n":1,"response_format":"b64_json"}'
```

成功响应示意：

```json
{"created": 1791111000, "data": [{"b64_json": "..."}]}
```

将第一张图片解码到文件：

```bash
python3 - <<'PY'
import base64, json
from pathlib import Path
response = json.loads(Path("response.json").read_text())
data = base64.b64decode(response["data"][0]["b64_json"], validate=True)
ext = ".png" if data.startswith(b"\x89PNG") else ".jpg" if data.startswith(b"\xff\xd8\xff") else ".webp"
output = Path("generated" + ext)
with output.open("xb") as file:
    file.write(data)
print(output)
PY
```

要用 Grok，将 `model` 换为 `grok-imagine-image-quality`，保留 `response_format=b64_json`。Gemini 用 Images API 生成时只返回 base64，`n` 使用 `1`；需要原生参数时用下一节的接口。

## 直接调用：GPT 改图

准备一张 PNG、JPEG 或 WebP 参考图。下面以 PNG 为例：

```bash
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/edits" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  --output edited-response.json \
  -F "model=gpt-image-2.6-sunburst" \
  -F "prompt=只把红苹果改成绿色，保持其他内容不变" \
  -F "n=1" \
  -F "response_format=b64_json" \
  -F "image=@./input.png;type=image/png"
```

让 curl 自动生成 multipart 的 `Content-Type` 和 boundary。JPEG 使用 `type=image/jpeg`，WebP 使用 `type=image/webp`。从响应的 `data[].b64_json` 保存图片，方法同上一节。另外两个 GPT 模型更换 `model` 即可。

GPT JSON 改图也已验证支持 `images:[{"image_url":"data:image/png;base64,..."}]`；上传本地文件仍推荐 multipart，避免手动拼接很长的 base64 JSON。

## 直接调用：Grok JSON 改图

需要直接返回 base64 时使用 JSON。先将图片编码成请求文件，再提交：

```bash
python3 - <<'PYCODE'
import base64, json
from pathlib import Path
payload = {
    "model": "grok-imagine-image-quality",
    "prompt": "只把红苹果改成绿色，保持其他内容不变",
    "n": 1, "response_format": "b64_json",
    "images": [{"image_url": "data:image/png;base64," + base64.b64encode(Path("input.png").read_bytes()).decode()}]
}
Path("grok-edit-request.json").write_text(json.dumps(payload))
PYCODE
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/edits" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  --data-binary @grok-edit-request.json --output edited-response.json
```

响应仍为 `data[].b64_json`，用前面的解码方式保存图片。JPEG/WebP 参考图替换 data URL 中的 MIME 类型。使用 helper 时，它会自动选择此 JSON 路径。

## 直接调用：Gemini 原生生成与改图

原生路径为 `/v1beta/models/{model}:generateContent`。请求中启用 `responseModalities=["TEXT","IMAGE"]`；改图时在文字指令旁加入 `inlineData`。下面会读取、编码、提交本地参考图，并把返回图片保存为 `gemini-edited.jpg/png/webp`：

```bash
python3 - <<'PY'
import base64, json, mimetypes, os, urllib.request
from pathlib import Path
source = Path("input.png")
model = "gemini-3.1-flash-image"
payload = {
    "contents": [{"role": "user", "parts": [
        {"text": "只把红苹果改成绿色，保持其他内容不变"},
        {"inlineData": {
            "mimeType": mimetypes.guess_type(source.name)[0],
            "data": base64.b64encode(source.read_bytes()).decode()
        }}
    ]}],
    "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}
}
url = os.environ["TAKO_BASE_URL"].rstrip("/") + f"/v1beta/models/{model}:generateContent"
request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
    "Authorization": "Bearer " + os.environ["TAKO_API_KEY"],
    "Content-Type": "application/json"
})
with urllib.request.urlopen(request, timeout=240) as response:
    result = json.load(response)
Path("gemini-response.json").write_text(json.dumps(result))
images = [part["inlineData"] for candidate in result.get("candidates", [])
          for part in candidate.get("content", {}).get("parts", [])
          if part.get("inlineData", {}).get("mimeType", "").startswith("image/")]
if not images:
    raise SystemExit("没有收到图片；检查响应中的安全拦截或错误提示")
for index, image in enumerate(images):
    extension = {"image/png":"png", "image/jpeg":"jpg", "image/webp":"webp"}[image["mimeType"]]
    path = Path(f"gemini-edited-{index+1}.{extension}")
    with path.open("xb") as output:
        output.write(base64.b64decode(image["data"], validate=True))
    print(path)
PY
```

生成新图时，删除 `inlineData` 那个 part，并换成生成图片的提示词。另一个 Gemini 模型替换 `model` 为 `gemini-3-pro-image`。原生接口可通过 `generationConfig.imageConfig.aspectRatio` 指定画幅，例如 `16:9`。

## 直接调用：多张参考图

目前 API 可以在同一次改图请求中使用多张参考图。2026-10-04 在 `tako-20261004-1254` 上，用两张独立图片实测 `gpt-image-2`、`gemini-3.1-flash-image`、`grok-imagine-image-quality` 的 JSON `images[].image_url` 路径均成功：第一张是橙色星星，第二张是蓝色月牙；提示词没有透露形状或颜色，三个结果都保留了两图对象。

![上排两张参考图，下排 GPT Image 2、Gemini Flash Image、Grok Image Quality 的实际双图结果](../assets/images/multi-reference-comparison.webp)

预览图经过压缩。两个测试输入另存为 [参考图一](../assets/images/multi-reference-1.webp) 和 [参考图二](../assets/images/multi-reference-2.webp)，供复制下面的请求试用。同样提示词再次生成，结果可能不同。

数量与入口要分清：

- `doubao-seedream-5.5` 支持最多 **10 张参考图**，Nano Banana 2.1 支持最多 **5 张**，Grok 上游限制最多 **3 张**；`tako-image.sh edit`（以及 `generate --image`）已原生支持可重复传入 `--image` 逐张提交多参考图：

```bash
./scripts/tako-image.sh edit \
  "Combine the TWO reference images into one flat illustration on a white background." \
  --image assets/images/multi-reference-1.webp \
  --image assets/images/multi-reference-2.webp \
  --model doubao-seedream-5.5 --size 2K --save-image output/multi-seedream.png
```

- 如需通过 `--mask` 做局部重绘，仅支持具备透明通道蒙版（涂抹区 `alpha=0`）的模型（如 `gpt-image-2` 系列）。
- `n=1` 指生成一张结果，和输入参考图数量无关。

若要直接用 curl 发送 JSON `images[].image_url` 多图编辑请求（在仓库根目录运行）：

```bash
python3 - <<'PY'
import base64, json
from pathlib import Path
sources = [Path("assets/images/multi-reference-1.webp"),
           Path("assets/images/multi-reference-2.webp")]
payload = {
    "model": "gpt-image-2",
    "prompt": "Combine the TWO reference images into one flat illustration on a white background. Put the object from the FIRST reference on the LEFT and the object from the SECOND reference on the RIGHT. Preserve the distinct shape and color of each reference object. Exactly two objects, equal visual scale, no extra objects, no text.",
    "n": 1,
    "response_format": "b64_json",
    "images": [{"image_url": "data:image/webp;base64," +
                base64.b64encode(source.read_bytes()).decode()}
               for source in sources]
}
Path("multi-edit-request.json").write_text(json.dumps(payload), encoding="utf-8")
PY
curl --fail-with-body -sS --max-time 240 "$TAKO_BASE_URL/v1/images/edits" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  --data-binary @multi-edit-request.json --output multi-edited-response.json
```

从 `multi-edited-response.json` 的 `data[].b64_json` 解码保存，方法同“直接调用：生成图片”（将其中的 `response.json` 替换为这个文件名）。更换自己的图片时，PNG/JPEG/WebP 对应的 data URL MIME 必须与实际文件一致；把图片用途和必须保留的特征写入提示词，并检查结果。

## 参数、费用与限制

- 默认从 `model`、`prompt`、`n=1` 开始。尺寸、质量、透明背景、蒙版、多参考图等参数的支持因模型和渠道而异，本指南没有承诺它们都可用。
- 改图是模型按指令重绘，不能保证每个像素保持不变。提示词中写清“只改变什么、必须保留什么”，并打开结果检查。
- 普通请求等待完整响应。GPT `stream=true` 已实测返回图片完成事件；需要自行解析 SSE，不能把流式响应当普通 JSON。Gemini 原生流式与 Images 兼容流式是不同契约，不要混用。
- 请求耗时取决于模型、队列和网络；示例等待最多 240 秒。超时后先检查用量日志和已有响应，避免重复生成、重复扣费。
- 费用以模型广场和用量日志为准。Gemini 的图像输出费用与文本费用不同；先生成一张验收，再扩量。
- 当前 Tako 不提供 `/v1/images/tasks/{id}` 轮询、Images 异步任务或批量任务 API。`/v1/images/variations` 返回未实现。

## 排错

| 现象 | 处理 |
| --- | --- |
| `401`，无效令牌 | 检查完整 Key、过期/禁用状态和 Key 剩余额度 |
| `403`，无权访问分组或模型 | 在控制台核对 Key 分组、模型限制和账户权限 |
| 余额/订阅额度不足 | 查看账户和订阅用量，确认计费来源；单独提高 Key 限额不会增加账户额度 |
| `invalid_request` / 参数错误 | 检查模型名、请求结构、张数和图片格式；`tako-20261002-1433` 等旧版可能把参数错误返回为 `500`；本次修复版返回 `400` |
| `429` / `503` | 查看限流或上游繁忙提示；不要无限重试 |
| 安全拦截、只返回文字、无图片 | 读取错误和 Gemini candidate 的拦截信息，调整提示词 |
| `200` 但 `data` 不存在 | 确认响应协议；Gemini 原生图片在 `candidates` 中 |
| Grok URL 下载超时/被拒 | 生成/改图请求指定 `response_format=b64_json`；不要把 Tako Key 发给图片 CDN |

收到 `200` 后还要确认有图片、能解码、可打开；改图还要对照参考图检查修改效果。
