# 出行规划总体架构

## 架构选择

采用前后端分离的模块化单体。Agent 使用内置 MCP 客户端调用只读工具，服务和客户端通过进程内消息流交互。同一轮可以重复使用连接。服务接收完成计算所需的地点、日期和偏好，返回数据和计算结果。会话、行程写入和撤销由后端工作流负责。

```mermaid
flowchart TB
    UI[聊天 地图 行程时间轴] --> API[FastAPI REST 与 SSE]
    API --> AG[LangGraph 会话工作流]
    AG --> N[需求提取与指代解析]
    AG --> MCP[内置 MCP 能力服务]
    MCP --> D[地点检索与交通比较]
    MCP --> P[时间轴计算与约束校验]
    D --> AD[供应商适配层]
    P --> AD
    AD --> MAP[高德或 OSM 服务配置]
    AD --> WEATHER[天气及官方信息]
    AG <--> MODEL[可配置模型服务]
    AG <--> DB[SQLite 会话 需求 计划版本]
    AD <--> CACHE[受政策约束的缓存与限流]
    P --> RESULT[结构化计划与地图图层]
    RESULT --> API
```

## 技术栈

| 部分 | 建议 | 理由 |
| --- | --- | --- |
| 前端 | React、TypeScript、Vite | 左右分栏、卡片与地图交互，不依赖 SSR |
| 前端状态 | Zustand + TanStack Query | 区分交互状态与服务端状态，计划只保留一个事实来源 |
| 地图 | 国内高德 JS API；开源配置用 MapLibre GL JS | MapAdapter 隔离 SDK，底图与数据另选 |
| 后端 | Python 3.12、FastAPI、Pydantic、httpx | 统一输入验证、异步调用和模型契约 |
| Agent | LangGraph | 多轮澄清、状态保存、工具分支和流式输出 |
| 存储 | SQLite、SQLAlchemy、迁移脚本 | 单机低成本，多实例再评估 PostgreSQL 与 Redis |
| 规划 | 候选筛选与局部搜索，复杂约束再引入 OR-Tools | 先保证小规模行程可行 |
| 模型 | 默认 OpenAI gpt-4.1-mini，Ollama 为可选适配 | 复用已有 OPENAI_API_KEY；控制输出和调用预算，不自动升级昂贵模型 |

实现时锁定经过验证的依赖版本。MapLibre 是渲染库，不自带底图、POI 和导航服务。[MapLibre 文档](https://maplibre.org/maplibre-gl-js/docs/)
LangGraph 处理状态和工作流，事实由工具与校验器提供。[LangGraph 文档](https://docs.langchain.com/oss/python/langgraph/overview)

## Agent 流程

文本与对象引用 → 提取需求变化并解析指代 → 检查关键信息 → 缺失则澄清 → 未确定目的地则筛选候选并等待选择 → 获取 POI 与路线 → 生成有限行程候选 → 校验约束 → 有限修复 → 原子保存新版本 → 输出解释和地图。

建议工具：discover_destinations、search_places、get_place_details、search_dining、search_attractions、get_routes、search_intercity_transport、get_weather、build_itinerary、validate_itinerary、revise_itinerary。工具输入经过结构验证，凭据只由后端配置。

模型负责理解偏好、选择工具和解释取舍，不编造坐标、营业时间、价格、班次或路程。区分用户明确输入与推断假设。修复循环设上限，例如两轮，仍不可行则展示冲突及可调整项。

## 规划算法与约束

目的地选择和日内游览分层处理。先以兴趣、距离、活动适配与数据完整度筛出约 8 至 12 个候选，再生成少量站点组合。

硬约束包括用户明确要求的返程时间、预约时段、必去点、活动限制和预算上限。软偏好包括少步行、少换乘、更多休息、低费用和少折返。先排除违反硬约束的方案，再进行归一化加权评分，最多给出省时、经济、舒适三种明显不同的取舍；不足三种时不凑数。

舒适度是应用定义的可解释指标，展示其步行量、换乘数和连续活动时长组成。时间轴计算到达、停留、用餐、休息、交通和缓冲，包含起点与返程点。游览时长和步行速度允许调整。

交通时间具有方向性；公交还依赖日期和出发时刻，不能当成固定对称矩阵。先粗筛，最终路线按实际出发时刻核算。仅为入选路段获取详细折线。接口不支持某模式矩阵时有限查询，不以直线估算冒充真实耗时。

复杂时间窗可考虑 OR-Tools；营业时间、服务时长等仍需本项目建模。[OR-Tools 时间窗示例](https://developers.google.com/optimization/routing/vrptw)

## 核心数据

| 实体 | 主要内容 |
| --- | --- |
| TripRequest | 出发点、日期时区、同行方式、兴趣主题、可选功能需求、预算币种与口径、偏好、硬约束、假设 |
| TransportOption | 一组有序接驳和跨城路段、门到门时长、人数与费用口径、席别、实时性、证据 |
| ServiceQuote | 门票或交通报价、适用日期和人群、起价或指定日价格、来源、有效期 |
| Destination | 区域、主题、季节、适用条件、证据来源 |
| Place | 内部 ID、供应商 ID、坐标和坐标系、类别、分字段证据、获取时间 |
| RouteLeg | 起终点、方式、查询日期时刻、距离米、时长秒、费用、几何、供应商 |
| Itinerary | ID、修订号、分日停靠点、路段、预算摘要、冲突和未知项 |
| Stop | 地点引用、到离时间、停留类型和时长、锁定状态 |
| Evidence | 来源、获取时间、有效期、事实或估算或未知状态 |
| Message | 文本、对象引用、关联计划版本、生成状态 |

金额使用整数分与 ISO 币种，区分按人、按车、按次和总价。未知费用为 null，确认免费才为 0。预算显示“已知合计 + 待确认费用”，不把不完整合计称为最终总价。

## 坐标与供应商边界

原始坐标带 WGS84、GCJ02 等显式类型。高德配置使用其原生坐标完成检索、算路和渲染；OSM 配置使用 WGS84，不直接混叠。

标准 GeoJSON 对外交换只使用 WGS84 的 [经度, 纬度]。高德原生路线保存在带 coordinate_system 的内部 MapGeometry，不冒充标准 GeoJSON。首版一个计划默认只采用一套位置供应商；跨供应商转换需核实条款、实现转换边界并用已知点检查，避免偏移。

## 目标目录

下列是实现阶段的目标结构，目前只创建顶层模块目录。

```text
Travel_agent/
  README.md
  .env.example
  docs/
  contracts/                  交互样例及后续正式 Schema
  backend/
    app/
      main.py
      api/                    会话 消息 地点 行程 能力
      agent/                  状态 工作流 工具 提示词
      domain/                 领域模型与规则
      planning/               目的地 候选 时间 评分 校验 修订
      providers/              位置 路线 旅游服务 天气 模型适配器
      storage/                仓储 迁移 checkpoint
      infrastructure/         配置 日志 缓存 限流 任务控制
  frontend/
    src/
      features/chat/
      features/map/           MapAdapter 及各 SDK 实现
      features/itinerary/
      features/trip-profile/
      shared/                 类型 HTTP 事件解析 组件
  tests/
  scripts/
  data/                       本地数据库与允许缓存的数据
```

## 可靠性与数据边界

供应商统一返回成功结果或明确错误：未配置、不支持、超时、限流、无结果、额度不足。真实模式不可静默切为演示模式。工具调用设超时、总次数和并发上限，安全查询才能退避重试。

缓存按供应商条款限定范围和期限。POI 详情按需查询，路线缓存包含时刻与模式，营业信息和天气短缓存。不把所有平台数据永久落库。

地图和聊天仅消费版本化结构化计划，文本不直接解析成图层。后端校验引用归属，外部网页与 POI 描述只能作为数据，不能改变系统指令。

默认不持续定位；日志不保存密钥、完整出行者敏感描述或精确住址。多用户部署时，每个会话和对象查询都检查所有权。

## 兴趣检索与多方式交通扩展

餐饮、景点推荐按兴趣、饮食要求、时间窗、预算和到达成本排序；高德评分仅为来源字段，不能称为美团或大众点评评分。详见 [餐饮景点与旅游服务](06-discovery-and-travel-services.md)。

跨城交通采用市内接驳、候车、铁路或航空、到达接驳的组合，不把地图公交结果当成余票服务。总时长与费用按同一人数和口径比较，详见 [多方式交通](07-multimodal-transport.md)。

模型加载规则见 [模型配置](08-model-configuration.md)。项目运行时读取环境凭据，不从股票业务模块导入配置或复制密钥。
