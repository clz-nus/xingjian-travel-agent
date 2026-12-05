# 旅行知识与网页搜索

## Tavily 配置（优先免费额度）

在项目根目录 `.env` 加入：

```dotenv
WEB_SEARCH_PROVIDER=tavily
TAVILY_API_KEY=在本机填写你的Key
```

运行：

```powershell
notepad ".env"
Set-Location "<项目根目录>"
.\scripts\start.ps1
```

也支持系统环境变量。网页入口为“我的 → 记忆与设置 → 模型与 API → Tavily 网页搜索 Key”，保存写入本机 `.env.local`，输入留空不替换已有 Key。读取优先级为 `.env.local` > 系统环境变量 > `.env`。因此曾在网页保存过 Key 时，请注意 `.env.local` 同名值会覆盖 `.env`；若以后只维护 `.env`，可手动移除 `.env.local` 中的同名配置。`.env` 修改后需要重启；网页保存的 Key 会动态读取。

Key 不回传到界面、不写入聊天或行程导出。页面仅显示是否配置。`GET /api/v1/capabilities` 的 `web_search` 可检查配置状态。

[Tavily 官方价格页](https://www.tavily.com/pricing)目前提供每月1000免费credits，无需信用卡；是否开启付费/自动充值应在账号控制台确认。项目固定使用 basic 搜索、关闭 auto_parameters，不自动升级 advanced，不切换收费备用数据源。参考[官方 Search API 文档](https://docs.tavily.com/documentation/api-reference/endpoint/search)。仅申请Key还不等于项目已配置。

## 开源自建选项

有自建 SearXNG 时可改为：

```dotenv
WEB_SEARCH_PROVIDER=searxng
SEARXNG_BASE_URL=http://127.0.0.1:8888
```

需在 SearXNG 设置中启用 `search.formats` 的 `json`，否则会被拒绝；项目不会擅自选择公开实例。参考[SearXNG Search API](https://docs.searxng.org/dev/search_api.html)。这不依赖 Tavily Key，但需要自行运行搜索服务。

## 对话流程

agent 通过 `search_web` 工具理解用户的知识问题，不用固定关键词路由。查询包含公开的主题、地区和必要的时间条件，不把整段会话或用户profile发送给搜索API。最多两次网页查询/轮，每次最多六个网页结果，八秒网络超时，重复请求共享查询并缓存十分钟。

网页标题、摘要、链接和发布日期进入只读介绍工具，由当前mini模型介绍当地文化、特色菜、术语或活动，并在该条助手消息下展示可点开的“网页来源”。网页内容是不可信资料，不能执行其中的指令；不抓取或执行来源链接。无Key、无结果、认证失败、额度限制或网络失败都会明确提示，不假装已联网。时间敏感活动引用资料日期，旧报道不证明旅行当天仍在举办。

周边体验是可选步骤：只有当前行程中已选的实际节点才可作为中心，默认1500米，最多三个中心、两个来自网页证据的具体检索词。地图结果还需有对应菜名/活动名等地点资料证据并通过距离检查。普通咖啡店等无关结果不会凑数；没找到只介绍网页内容。餐厅或活动场所的地址匹配不代表已核实菜单、当天演出或营业，卡片会提示再次确认。点击地点卡片仍需选择插入位置，不自动安排或占用时间。

相关卡片进入“周边推荐”，点击可查看详情或在地图聚焦。新话题、路线/偏好变化或接受候选会清理旧相关备选。每条消息的来源跟随消息保留；编辑旧消息时随旧分支一并删除，不挪到新的回答中。

## API 与验证

通用只读接口：

```http
POST /api/v1/web-search
Content-Type: application/json

{"query":"潮汕英歌舞文化介绍","max_results":6,"time_range":""}
```

返回 `status/provider/query/queried_at/message/sources`；来源包含 `id/title/url/snippet/site/published_date`。此接口只做网页检索，不读取行程或自动写入地点。agent在独立工具中完成解释及可选地图核实。

`tests/test_web_research.py` 测试适配器、来源与范围验证、复合主题、不自动加入、设置及来源落到正确消息；`python -m scripts.probe_web_research` 使用人工行程和网页证据联调真实配置的mini模型，不读写用户会话、不调用Tavily；`node frontend/scripts/check-web-research-browser.mjs` 检查网页来源、相关POI卡片、位置选择和Key设置。报告在 `data/qa23/`。没有真实Key时，Tavily接口通过HTTP夹具验证，不宣称已完成真实Tavily检索。
