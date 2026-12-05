# 行间 · 出行规划 Agent

用聊天和地图一起规划旅行。从同行人、日期、预算和兴趣出发，比较去哪玩、在哪吃、怎么走。选定的安排在地图和每日时间轴中同步，备选地点可以先留在推荐里。

## 界面预览

截图取自行间的演示工作区。示例地点、行程和车次仅用于展示操作界面。

| 地图规划与对话 | 每日行程与时间轴 |
| --- | --- |
| [![地图、聊天与地点列表](docs/screenshots/map.jpg)](docs/screenshots/map.jpg) | [![行程时间轴与站点](docs/screenshots/itinerary.jpg)](docs/screenshots/itinerary.jpg) |

| 周边推荐 | 交通方案 |
| --- | --- |
| [![按城市和偏好组织的游玩与餐饮备选](docs/screenshots/recommendations.jpg)](docs/screenshots/recommendations.jpg) | [![车次、接驳和交通方案对比](docs/screenshots/transport.jpg)](docs/screenshots/transport.jpg) |

| 我的空间与旅行足迹 | 手机端 |
| --- | --- |
| [![旅行足迹及归档统计](docs/screenshots/footprints.jpg)](docs/screenshots/footprints.jpg) | [![手机端折叠的行程推荐](docs/screenshots/mobile.jpg)](docs/screenshots/mobile.jpg) |

## 快速启动

以下命令以 Windows PowerShell 为例。准备 Git、Python 3.12 或 3.13 和 Node.js 22，再克隆仓库并启动。

```powershell
git clone https://github.com/clz-nus/xingjian-travel-agent.git
Set-Location .\xingjian-travel-agent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
Copy-Item .env.example .env
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

如果装的是 Python 3.13，把第一条命令里的 `-3.12` 换成 `-3.13`。浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。启动脚本会构建前端，并在首次启动时安装交通适配器的 Node.js 依赖。端口被其他程序占用时，可加 `-Port 8010`。

复现锁定的 Python 依赖环境时，可以将 `requirements.txt` 换成 `requirements.lock.txt`。Windows x64 也可在完成上述依赖安装和前端构建后运行 `.\.venv\Scripts\python.exe scripts/build_windows_portable.py` 生成便携 ZIP。解压后双击 `Start-Xingjian.cmd`，接收方可在本机配置自己的服务凭据。

## 使用指南

1. **新建计划**。填入目的地、日期、天数、同行人和出行偏好。计划建立后，可以继续用表单或聊天调整。
2. **比较与选择地点**。搜索景点、餐厅或住宿，点开地图上的地点名片，也可以把地点拖进聊天框请助手比较。选中后可指定日期和前后位置。景点更看重匹配度和吸引力，用餐更看重当天路线和接驳距离。
3. **查看每天的安排**。在时间轴调整站点、交通和停留时长，或插入休息、自由活动。确定的变化会同步到相关页面，涉及当天负荷时，聊天区会单独显示评价。
4. **比较与应用交通**。设置行程日期后查询可用车次和航班。应用一个方案后，站点、接驳和候车时间会写入相应日期。班次和参考价格以数据源当次返回为准，订票请走官方入口。
5. **继续修改或保存**。可以撤销行程修改、编辑较早的聊天消息后重新生成后续内容，也可以收藏、查看、引用或导出行程。导出支持 Markdown、JSON、纯文本和 PDF。

有起止城市、两天以上安排时，可以试试这条复合需求：

> 第一天上午从莆田到深圳，下午选几个方便老人慢逛的地方。第二天午饭想吃清淡的，然后下午返程，帮我比较动车和开车。景点和餐厅先给备选。

## 服务配置

首次启动可直接体验演示模式。真实地图、模型和联网查询按需配置。密钥可通过本地配置文件或进程环境提供，优先级依次为 `.env.local`、进程环境、`.env`。也可在网页的「我的」里打开模型与 API 设置，填写界面支持的配置项。

| 用途 | 配置 |
| --- | --- |
| 对话与规划 | `OPENAI_API_KEY`，默认 `LLM_MODEL=gpt-4.1-mini`。使用兼容服务时可设置 `LLM_BASE_URL`。 |
| 真实地图、地点与路线 | `DATA_MODE=live`，配置 `AMAP_WEB_SERVICE_KEY`、`AMAP_JS_API_KEY`，并按高德应用配置填写 `AMAP_JS_SECURITY_CODE` 或安全代理 `AMAP_JS_SERVICE_HOST`。 |
| 天气 | 按行程日期和地点通过 Open-Meteo 查询天气。 |
| 动车和高铁 | 默认启用 `RAIL_MCP_ENABLED=true`，通过本地只读 `12306-mcp` 查询，机场组合方案中的铁路接驳也走同一适配器。 |
| 航班 | 按需设置 `FLYAI_ENABLED=true` 和 `FLYAI_API_KEY`，或配置模板里的飞常准试用服务。没有核实班次时展示路线估算。 |
| 网页搜索 | `WEB_SEARCH_PROVIDER=tavily` 和 `TAVILY_API_KEY`。也可使用启用 JSON 输出的自建 SearXNG，设置 `WEB_SEARCH_PROVIDER=searxng` 和 `SEARXNG_BASE_URL`。 |

完整变量见 [.env.example](.env.example)。本地 SQLite 数据默认位于 `data/`。不要把配置文件、SQLite 数据或本地邀请链接提交到仓库。测试人员可在各自电脑运行便携包，也可按[邀请预览指南](docs/14-preview-sharing.md)临时共享。

## 技术架构

```mermaid
flowchart LR
    UI[React + TypeScript] <-->|REST / SSE| API[FastAPI]
    API <--> Agent[LangGraph 对话与任务编排]
    Agent <--> LLM[OpenAI 或兼容模型]
    Agent --> Plan[约束校验与行程计算]
    Agent --> Tools[地图、铁路、航班、天气、网页搜索]
    Plan --> State[SQLite 会话、计划与版本]
    API <--> State
```

- **编排**。模型结合行程偏好、历史上下文和当前选中对象拆解需求。工具结果经过日期、城市、终端和位置检查，然后生成可比较的候选或更新已确认的行程。
- **计划与状态**。时间轴按停留、交通及缓冲时间计算。会话修订和状态事件驱动视图同步，建议和已选安排可以在界面上明确区分。
- **适配器**。后端负责外部查询与凭据。铁路和航班各有数据来源，班次或票价缺失时会标明状态。网页搜索会把出处随解释一起展示。

| 目录 | 内容 |
| --- | --- |
| `frontend/` | Vite 前端，地图、对话、时间轴与响应式工作区 |
| `backend/app/` | FastAPI 路由、Agent、规划计算、数据源适配和存储 |
| `services/` | 铁路与航班的 Node.js 依赖和适配入口 |
| `contracts/` | 规划数据契约 |
| `tests/`、`frontend/scripts/` | 后端回归与前端界面检查 |
| `scripts/` | 本地启动、回归探针、预览分享与 Windows 便携包构建 |

更多设计细节见[架构设计](docs/02-architecture.md)、[交通方案](docs/07-multimodal-transport.md)、[网页搜索](docs/09-web-search.md)与[行程保存和恢复](docs/13-trip-lifecycle.md)。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:ui
```

完整浏览器回归使用 Playwright。首次在 `frontend/` 运行 `npx.cmd playwright install chromium`，保持 8000 端口的本地服务运行，再执行 `npm.cmd --prefix frontend run test:audit`。浏览器用例的演示夹具随仓库提供。也可设置 `PLAYWRIGHT_CHROME_PATH` 使用本机已安装的 Chrome。
