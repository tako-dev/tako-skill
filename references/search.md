# 网页搜索

用 Tako 搜索并获得回答与来源。**纯 HTTP `curl` 即可直接调用，无需 Node 或 Python**；内置的 `scripts/tako-search.sh` 同样使用纯 Bash + `curl`。

[返回首页](../README.md) · [模型广场（实时目录）](catalog.md) · [配置 Key](../docs/getting-started.md) · [排错](../docs/troubleshooting.md)

## 纯 HTTP `curl` 直接调用（零依赖）

```bash
curl --fail-with-body -sS --max-time 60 "$TAKO_BASE_URL/v1/search" \
  -H "Authorization: Bearer $TAKO_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"query":"capital of Japan","count":3}'
```

或使用纯 Bash + `curl` 包装脚本（零 Python/Node）：

```bash
./scripts/tako-search.sh "capital of Japan" --count 3
./scripts/tako-search.sh "capital of Japan" --provider groq --count 3
```

有 `results` 时应得到标题、链接和摘要；回答在 `answer`。助手应引用实际返回的 `results[].url`，不要自行编造引用。

## 参数与接口

`POST $TAKO_BASE_URL/v1/search`，鉴权为 `Authorization: Bearer $TAKO_API_KEY`。

| 字段 | 必填 | 含义 |
| --- | --- | --- |
| `query` | 是 | 非空查询文本 |
| `count` | 否 | 默认 5，最多 20 |
| `provider` | 否 | `groq`、`grok`、`grok_x`；只筛选服务族，不指定渠道。`kab` 已随 2026-11-21 KAB 下线，不再是可用 provider |

## 读取结果

响应格式示意：

```json
{
  "query": "capital of Japan",
  "provider": "groq",
  "answer": "Search results for: capital of Japan…",
  "results": [
    {"title": "Capital of Japan", "url": "https://en.wikipedia.org/wiki/Capital_of_Japan", "snippet": "…"}
  ]
}
```

部分 Groq 请求可能只返回 `answer`，空 `results` 不一定是失败。没有来源时明确说明，不要编造 URL。搜索也消费账户或订阅额度（可随时通过 `curl -fsS "$TAKO_BASE_URL/api/catalog?q=web_search&format=text"` 查看最新费率）。
