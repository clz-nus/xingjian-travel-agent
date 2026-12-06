# 行间 · 出行规划 Agent

行间是一个面向自由行的交互式出行规划项目，覆盖旅行需求收集、地点探索、城市间交通比较、每日路线编辑与行程保存。前端把聊天、地图、时间轴和推荐放在同一个工作区。用户可以用自然语言提出复合需求，也可以直接操作地图和日程，两种入口都更新同一份行程状态。

规划可以在探索和落实之间反复调整。景点、餐厅与交通会先以备选呈现，用户可以比较、调整条件或继续查找。选定后再放进当天路线，系统会更新地图、停留时间和后续接驳。项目可在本地运行，包含无需密钥的演示模式，也支持接入真实地图、模型和查询服务。

[功能与截图](#功能与截图) · [快速启动](#快速启动) · [服务配置](#服务配置) · [技术架构](#技术架构) · [测试与开发](#测试与开发)

## 功能与截图

截图来自实际应用界面，使用合成行程、地点和票务数据。每个模块下可展开具体操作，点击截图可查看原图。

### 新建计划与地点探索

点「新计划」登记出发城市、目的地、日期和天数。还可填写同行人、儿童年龄、宠物、预算、步行上限、旅行目的、兴趣和饮食偏好。先填已知内容，后续可从「出行偏好」或聊天补充。

地图用不同标记显示候选与已加入的地点。点选一个地点会打开名片并聚焦到该点。可以查看资料、暂存地点、加入行程，或拖进聊天框继续讨论。名片会按数据源展示地址、图片、开放时间、参考人均或攻略入口，缺失资料会标明待核实。

[![聊天、候选地点和行程路线](docs/screenshots/map.jpg)](docs/screenshots/map.jpg)

<details>
<summary>行前调查</summary>

首次创建计划时，可以填写出发地、目的地、天数、同行人及偏好。

[![填写目的地、同行人、日期与旅行偏好](docs/screenshots/new-trip.jpg)](docs/screenshots/new-trip.jpg)

</details>

<details>
<summary>地点名片</summary>

从地图或候选列表打开地点名片，可以继续查看资料、加入行程或带入聊天。

[![查看地点资料并决定是否加入](docs/screenshots/place-details.jpg)](docs/screenshots/place-details.jpg)

</details>

<details>
<summary>手机端怎么操作</summary>

手机端在底部切换模块，展开游玩或餐饮推荐后再查看具体候选。

[![移动端按类别折叠推荐与餐饮内容](docs/screenshots/mobile.jpg)](docs/screenshots/mobile.jpg)

</details>

### 对比景点、美食与旅行资料

城市探索会根据本轮目的地、主题和偏好组织游玩备选。例如「从深圳去广州玩」使用广州的搜索范围。景点优先考虑需求匹配和体验特色，结合可用的评分或知名度线索。附近用餐更看重饮食限制、预算，以及与当天实际路线的距离。

在地点卡上选中两个或多个地点，可以并排比较信息。也可在聊天中要求分别查找各地点附近的午餐或晚餐，餐厅会按搜索中心分组。问到民俗、活动或特色菜时，配置了网页搜索的 Agent 能在答复中附上来源。有已选行程点、且附近查到与话题相关的地点时，再提供可选的地图结果。

[![按当天游玩城市组织备选](docs/screenshots/recommendations.jpg)](docs/screenshots/recommendations.jpg)

<details>
<summary>多地点与周边用餐比较</summary>

两个候选地点并排显示，沿各自中心查餐厅时会分组保留。

[![对比两个地点并按中心组织用餐结果](docs/screenshots/place-comparison.jpg)](docs/screenshots/place-comparison.jpg)

</details>

<details>
<summary>网页来源与话题相关地点</summary>

聊天中的资料来源可以展开查看。查到相关地点时，右侧会出现可选卡片。

[![在聊天中查看网页链接，在推荐页查看相关地点](docs/screenshots/web-sources.jpg)](docs/screenshots/web-sources.jpg)

</details>

### 编排每天的行程

选定地点后可指定某天的开头或某个节点之后。已经加入的节点可以拖动，也可用「调整位置」跨天移动。打开节点可编辑建议停留时长、最早到达时间及入站交通。空白自由节点可作为休息，填入内容后也可安排自定义活动。

路线包含停留、交通和缓冲时间。应用修改后，地图与时间轴会同步更新。行程负荷偏高时会有独立提示，可保留安排或考虑把游玩点移到更合适的一天。用餐和休息占日程时间，单独统计。可从日期栏打开当天预报，按天气建议调整活动。

[![区分游玩节点与节点间的交通](docs/screenshots/itinerary.jpg)](docs/screenshots/itinerary.jpg)

<details>
<summary>插入自由节点</summary>

在指定节点之间留出一段时间，可以自行命名，也可以留空作为休息。

[![为自由活动或休息预留时间](docs/screenshots/free-node.jpg)](docs/screenshots/free-node.jpg)

</details>

<details>
<summary>当天行程评价</summary>

左侧独立卡片提示已修改行程的负荷，右侧仍可查看当天时间轴。

[![按日期查看负荷提醒，聊天里的提示独立显示](docs/screenshots/day-feedback.jpg)](docs/screenshots/day-feedback.jpg)

</details>

### 比较交通并应用方案

「交通安排」支持逐段比较市内交通，也能根据出发地、目的地和日期比较城际方案。动车、高铁及机场铁路接驳由 12306 MCP 查询。若出发地或目的地没有合适机场，可比较周边机场的地面接驳，或动车与机场接驳的组合。

先核对方案适用日期、起止车站、发到时刻和全程耗时，再点「应用此方案」或在聊天中明确选用。车站、机场、候车及接驳会按方案写入对应行程。缺少班次、票价或余票时，界面会标明数据状态。购票由用户通过相应查询入口完成。

[![城际交通卡片与班次、接驳和查询入口](docs/screenshots/transport.jpg)](docs/screenshots/transport.jpg)

### 修订对话、收藏、回看与导出

可用时间轴的「撤销」回退安排，也可以编辑早先的用户消息并重新生成。重新生成会以被编辑消息提交前的状态为起点，替换该消息及其后续对话与派生结果。重新发送前可以取消编辑。

「我的行程」可回看已保存的行程，「收藏」可保存当前计划快照、查看旧快照或将其中的安排引入新计划。「我的」内可以查看按年份汇总的旅行足迹，维护个人偏好和聊天保留设置。行程可导出为 PDF、TXT、Markdown 或 JSON。

[![在收藏库查看或引用已保存的行程](docs/screenshots/favorites.jpg)](docs/screenshots/favorites.jpg)

<details>
<summary>编辑早先的对话</summary>

编辑消息时，可继续调整文本和引用，再保存并重新生成。

[![编辑用户消息再重新生成对应结果](docs/screenshots/edit-message.jpg)](docs/screenshots/edit-message.jpg)

</details>

<details>
<summary>选择导出格式</summary>

用导出菜单选择 PDF、TXT、Markdown 或 JSON。

[![PDF、TXT、Markdown 与 JSON 四种导出格式](docs/screenshots/export.jpg)](docs/screenshots/export.jpg)

</details>

<details>
<summary>查看旅行足迹</summary>

在「我的」中按年份查看旅行记录，省份的颜色随记录数量变化。

[![按年份汇总的省级旅行足迹](docs/screenshots/footprints.jpg)](docs/screenshots/footprints.jpg)

</details>

### 一条复合需求示例

在设置好出发城市、旅行首日和偏好后，可以试着发送：

> 第一天从莆田到深圳，下午推荐几个适合陪老人慢逛的地方。第二天帮我找清淡的午饭，再比较下午回莆田的动车和自驾。景点、餐厅和车次都先留给我选。

查看推荐页里的游览与用餐备选，切到交通页核对第二天的返程方向和时段。确定某一项后，可以用按钮应用，也可以在聊天中指名选用。回到行程详情即可检查它是否落在正确的日期和位置。

## 快速启动

以下以 Windows PowerShell 为例。准备 Git、Python 3.12 或 3.13 和 Node.js 22，并使用有仓库访问权限的 GitHub 账号。

```powershell
git clone https://github.com/clz-nus/xingjian-travel-agent.git
Set-Location .\xingjian-travel-agent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

使用 Python 3.13 时，创建虚拟环境的参数改为 `-3.13`。启动脚本会按需构建前端，并安装铁路和航班适配层的 Node.js 依赖。浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。退出服务按 Ctrl+C，端口有冲突可在启动命令末尾加 `-Port 8010`。

如需按锁定版本安装 Python 依赖，可以使用 `requirements.lock.txt`。完成依赖安装和前端构建后，运行 `.\.venv\Scripts\python.exe scripts/build_windows_portable.py` 可生成 Windows x64 便携 ZIP。解压后双击 `Start-Xingjian.cmd` 即可运行。通过浏览器链接邀请测试者的做法见[邀请预览指南](docs/14-preview-sharing.md)。

## 服务配置

默认可用演示模式。真实地图、模型和联网服务按需启用。后端配置优先级为 `.env.local`、进程环境、`.env`。修改 `.env` 后重启服务。网页入口「我的 → 记忆与设置 → 模型与 API」可填写界面支持的项目，保存到本机的 `.env.local`。

| 用途 | 配置和数据源 |
| --- | --- |
| 对话与规划 | `OPENAI_API_KEY`，默认模型 GPT-4.1 mini，通过 `LLM_MODEL` 指定。使用支持工具调用的兼容服务时可设置 `LLM_BASE_URL`。 |
| 地图、地点与路线 | `DATA_MODE=live`。`AMAP_WEB_SERVICE_KEY` 用于服务端地点和路线查询，`AMAP_JS_API_KEY` 用于网页地图。按高德应用配置填写 `AMAP_JS_SECURITY_CODE` 或 `AMAP_JS_SERVICE_HOST`。 |
| 天气 | Open-Meteo。按行程日期和适用地点请求预报。 |
| 铁路 | `RAIL_MCP_ENABLED=true`，默认启用。本地 12306 MCP 提供只读车次查询，也用于航班组合方案中的铁路接驳。 |
| 航班 | `FLYAI_ENABLED=true` 与 `FLYAI_API_KEY`。也可按模板配置飞常准试用。班次不可用时按方案展示明确标注的估算。 |
| 网页资料 | `WEB_SEARCH_PROVIDER=tavily` 与 `TAVILY_API_KEY`。自建 SearXNG 可设 `WEB_SEARCH_PROVIDER=searxng` 和 `SEARXNG_BASE_URL`，服务需提供 JSON 结果。 |

配置项见 [.env.example](.env.example)，SQLite 数据默认位于项目的 `data/` 目录。分享代码或便携包时，请将本机密钥、行程数据库和个人配置留在本地。

## 技术架构

### 总体架构

[![总体架构图，展示 React 前端、FastAPI、LangGraph Agent、模型、SQLite、业务能力及外部查询服务](docs/diagrams/system-architecture.png)](docs/diagrams/system-architecture.png)

日程与聊天共用 FastAPI 接口和会话存储。LangGraph 分为意图理解、任务执行和结果整理三个节点。模型通过业务能力访问地图、交通和其他数据源。

### 一轮对话怎么运行

[![Agent 两栏工作流，左栏理解与校验，右栏执行、保存与同步](docs/diagrams/agent-workflow.png)](docs/diagrams/agent-workflow.png)

左栏从输入走到参数校验，通过后转入右栏。遇到可修正的调用，后端会带着校验结果重试；仍缺少必要信息时，在对话中补问。

1. **建立上下文。** FastAPI 读取当前会话版本，解析地图引用，再把已填偏好、各日已选节点、当前交通段、可见候选和未完成的追问交给模型。补充一句「12 月 8 日」时，待办上下文允许继续上次的查询。
2. **编译意图。** `understand` 由模型输出原生函数调用。后端把旅行日序、相对日期、指定日期和时段解析为任务参数。复合请求按需复核覆盖情况。地点指代无法绑定时补问，含糊的讨论保持为只读操作。
3. **执行与校验。** `execute` 使用经过校验的任务及依赖。比如「多玩一天、返程延到第三天、先查动车」先扩展计划和更新返程意向，再按第三天查询。新车次保留为候选。已知子任务失败时回退该步的暂存状态，独立任务可继续。
4. **归纳和同步。** 回复依据可用的查询结果及已完成的变更组织。推荐可提前通过 SSE 刷新。正式提交一轮结果后，前端以同一会话快照更新各页面，并根据本轮实际产出的结果切到相应视图。

### 业务能力与模型工具

模型使用已注册的函数工具表达意图，业务模块负责校验参数、查询数据和更新行程状态。

| 能力 | 模型工具 | 代码与结果 |
| --- | --- | --- |
| 游玩探索 | `find_places`、`plan_visits` | [recommendation_scope.py](backend/app/recommendation_scope.py)、[recommendations.py](backend/app/recommendations.py) 按城市、时段和地点相关性生成候选，过滤过期结果。 |
| 美食与多地点比较 | `food`、`compare_places` | [place_comparison.py](backend/app/place_comparison.py)、[meal_dependencies.py](backend/app/meal_dependencies.py) 保留各用餐中心及对应地点，日程变化后判断哪些结果需要刷新。 |
| 旅行知识查询 | `search_web` | [web_search.py](backend/app/web_search.py)、[travel_research.py](backend/app/travel_research.py) 返回网页来源，可在已选节点附近核实与话题相关的地点。 |
| 交通编排 | `compare_transport`、`update_transport`、`apply_transport` | [transport_planner.py](backend/app/transport_planner.py)、[airport_connections.py](backend/app/airport_connections.py)、[rail_mcp.py](backend/app/rail_mcp.py) 生成和验证站点组合，查询班次，应用时插入交通链。 |
| 行程变更 | `revise_itinerary`、`edit_nodes`、`add_free_node`、`schedule_place`、`choose_place` | [itinerary_revision.py](backend/app/itinerary_revision.py)、[stop_placement.py](backend/app/stop_placement.py)、[planning.py](backend/app/planning.py) 处理日程结构、节点位置和时间重算。 |
| 偏好与行程管理 | `update_profile`、`update_preferences`、`manage_trip` | [trip_brief.py](backend/app/trip_brief.py)、[workspace.py](backend/app/workspace.py)、[rich_exports.py](backend/app/rich_exports.py) 提供偏好更新、行程管理和导出。 |
| 澄清 | `ask_user` | [conversation_context.py](backend/app/conversation_context.py) 提供待办请求上下文，用户补充信息后可继续处理。 |

工具定义、执行图和回复生成分别在 [native_agent.py](backend/app/native_agent.py)、[agent.py](backend/app/agent.py) 与 [conversation_reply.py](backend/app/conversation_reply.py)。未配置模型的演示模式使用 [offline_interpreter.py](backend/app/offline_interpreter.py)，适合体验基本操作。配置模型后可体验上下文理解和多工具协作。

### 本地 MCP 工具

支持 MCP 的客户端可通过 `stdio` 启动行间的只读工具。它和网页共用地点查询、交通比较及时间轴计算模块。预览直接处理本次传入的地点和节点，网页行程、个人设置和方案应用仍在应用内处理。

| 工具 | 输入与结果 |
| --- | --- |
| `search_places` | 按城市和关键词返回地点候选，可将地点快照传给下面的工具。 |
| `compare_transport` | 传入起止地点，可指定出发日期、最早时间和交通方式，返回方案、耗时和查询状态。 |
| `preview_itinerary` | 传入按顺序排列的多日节点，可指定停留时长、日期和交通，返回各天时间轴及提示。 |

在项目根目录安装可选依赖。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
```

支持 `mcpServers` 配置的客户端，可按下面的格式注册。把两个路径换成你的项目路径。

```json
{
  "mcpServers": {
    "xingjian": {
      "command": "C:/path/to/xingjian-travel-agent/.venv/Scripts/python.exe",
      "args": ["-m", "backend.app.mcp_server"],
      "env": {
        "PYTHONPATH": "C:/path/to/xingjian-travel-agent",
        "XINGJIAN_MCP_MODE": "demo"
      }
    }
  }
}
```

默认使用杭州演示数据。先用 `search_places` 搜「景点」，选两个地点比较交通，再把它们放进 `preview_itinerary` 的 `stops` 列表。每条元素形如 `{"place": 地点快照, "day": 1, "minutes": 60}`。要查真实地点和交通，可把 `XINGJIAN_MCP_MODE` 设置为 `live`，并按上方服务配置提供本机凭据。MCP 客户端会自行启动 `stdio` 进程。


### 状态、版本与 API

- **状态层。** 行程配置、已选节点、各日时间轴、候选推荐和聊天记录保存在会话内。地点浏览上下文承载临时结果。收藏作为快照保存。聊天编辑通过检查点恢复到旧消息之前，再走一遍当前编排，并清理被替换分支派生的状态。
- **写入与回退。** 写请求携带 `expected_revision`，后端按会话串行处理并检查版本。聊天请求还携带 `client_request_id`，以便识别同一轮的重复提交。撤销安排和编辑消息各有自己的恢复入口。
- **API 与 SSE。** `POST /api/v1/conversations/{id}/turns` 创建聊天轮次，`GET /api/v1/turns/{id}/events` 订阅结果。`recommendations.preview` 提供预览，`itinerary.committed` 下发已保存的会话，`map.focus` 和 `workspace.navigate` 更新焦点与视图。

进一步参考[架构设计](docs/02-architecture.md)、[多方式交通](docs/07-multimodal-transport.md)、[网页搜索](docs/09-web-search.md)、[行程保存与恢复](docs/13-trip-lifecycle.md)及[事件示例](contracts/stream-events.example.json)。

## 测试与开发

| 路径 | 内容 |
| --- | --- |
| `frontend/` | Vite、React、TypeScript 界面与浏览器回归夹具 |
| `backend/app/` | FastAPI、LangGraph、业务能力模块、服务适配与存储 |
| `services/` | 12306 MCP 与 FlyAI 的 Node.js 依赖和适配入口 |
| `contracts/` | 请求和流式事件示例 |
| `tests/` | 后端回归测试 |
| `scripts/` | 启动、排查、临时预览与 Windows 便携构建 |

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:ui
```

完整浏览器回归使用 Playwright。首次在 `frontend/` 运行 `npx.cmd playwright install chromium`，保持 8000 端口有本地服务后，回到项目根目录执行 `npm.cmd --prefix frontend run test:audit`。也可设置 `PLAYWRIGHT_CHROME_PATH` 使用本机 Chrome。浏览器回归通过合成数据验证跨页跳转、移动端折叠、历史消息编辑、地点对比和查询状态。
