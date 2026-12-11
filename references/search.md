# 网页搜索

用 Tako 搜索并获得回答与来源链接。**纯 HTTP `curl` 即可直接调用，无需 Node 或 Python**；内置的 `scripts/tako-search.sh` 同样使用纯 Bash + `curl`。

[返回首页](../README.md) · [模型广场（实时目录）](catalog.md) · [配置 Key](../docs/getting-started.md) · [排错](../docs/troubleshooting.md)

## 1. 先动态查询当前实时可用的搜索来源（无需 Key）

```bash
# 查看当前启用了哪些搜索来源（provider）与最新定价
curl -fsS "$TAKO_BASE_URL/api/catalog?capability=search&format=text"
# 或纯 Bash 脚本：./scripts/tako-catalog.sh list --capability search
```

JSON 响应顶层的 `search_providers` 数组及 `web_search.params` 也会动态列出当前所有启用来源（如 `workbuddy`、`deepseek`、`google`、`grok`、`grok_x`、`kiro` 等）。

## 2. 纯 HTTP `curl` 直接搜索（零依赖）

```bash
# 智能路由 / 多源聚合（默认省略 provider）
curl --fail-with-body -sS --max-time 60 "$TAKO_BASE_URL/v1/search" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"query":"capital of Japan","count":5}'

# 指定特定来源（例如 deepseek / google / grok / grok_x / workbuddy / kiro）
curl --fail-with-body -sS --max-time 60 "$TAKO_BASE_URL/v1/search" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"query":"capital of Japan","provider":"deepseek","count":5}'
```

或使用纯 Bash + `curl` 包装脚本（零 Python/Node）：

```bash
./scripts/tako-search.sh "capital of Japan" --count 5
./scripts/tako-search.sh "capital of Japan" --provider google --count 5
```

有 `results` 时应得到标题、链接和摘要；回答在 `answer`。助手应引用实际返回的 `results[].url`，不要自行编造引用。

## 3. 参数与接口

`POST $TAKO_BASE_URL/v1/search`，鉴权为 `Authorization: Bearer $TAKO_API_KEY`。

| 字段 | 必填 | 含义 |
| --- | --- | --- |
| `query` | 是 | 非空查询文本 |
| `count` | 否 | 默认 5，最多 20 |
| `provider` | 否 | 省略或 `"auto"` 时按优先级智能路由（或在控制台启用多源聚合 `aggregate` 并发合并）；显式指定可选：`workbuddy`、`deepseek`、`google`（别名 `gemini`）、`grok`、`grok_x`（X/Twitter 搜索）、`kiro`、`xiaomi`（别名 `mimo`）、`groq`。实际启用列表以 `GET /api/catalog?capability=search&format=text` 为准（`kab` 已下线）。 |

## 4. 读取结果

响应格式示意：

```json
{
  "query": "capital of Japan",
  "provider": "deepseek",
  "answer": "Search results for: capital of Japan…",
  "results": [
    {
      "title": "Capital of Japan",
      "url": "https://en.wikipedia.org/wiki/Capital_of_Japan",
      "snippet": "…",
      "source": "deepseek"
    }
  ]
}
```

- 在控制台 **个人中心 → AI 服务设置** 开启 **Aggregate（多源聚合）** 时，响应 `provider` 为 `"aggregate"`，每条 `results[]` 会附带 `source` 字段标记具体来源。
- 部分渠道可能只返回 `answer`，空 `results` 不一定是失败；没有来源时如实说明，不要编造 URL。搜索消费账户或订阅额度。
