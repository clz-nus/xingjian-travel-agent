# 出行规划 API 选型

核对日期：2026 年 11 月 30 日。免费额度、地域覆盖和授权以接入时账户控制台为准；开源代码、开放数据和免费托管服务分别核实。

## 推荐组合

国内体验优先：高德 JS API + 高德 Web 服务 + 可选 Open-Meteo + 可配置模型。模型默认使用 OpenAI gpt-4.1-mini 并读取现有 OPENAI_API_KEY；本地 Ollama 保留为可选方案。模型仍需验证中文需求提取和工具调用。

开源可控优先：MapLibre + 有许可的 OSM 底图 + 自建 Photon + 区域 Overpass 或本地 POI + 自建 openrouteservice 或 OSRM。公交另需 GTFS 与 OpenTripPlanner。引擎开源不等于拥有完整国内公交运营数据，首版先保留接口，逐项扩展。

## 能力对照

| 能力 | 国内方案 | 开源或开放方案 | 首版选择 |
| --- | --- | --- | --- |
| 地图标记折线 | 高德 JS API 2.0 | MapLibre GL JS + 独立底图 | 高德默认，MapAdapter 隔离 |
| 地址与逆编码 | 高德编码接口 | 自建 Photon 或 Nominatim | 高德，不默认启用公共 Nominatim |
| 景点餐饮休息点 | 高德 POI 搜索与详情 | 区域 Overpass 或 OSM 数据导入 | 高德 + 审核过的目的地目录 |
| 输入提示 | 高德输入提示 | 自建 Photon | 输入防抖与过期请求取消 |
| 道路路线 | 高德驾车步行骑行 | ORS 或 OSRM | 同一人数口径比较，骑行按用户偏好启用 |
| 公交地铁换乘 | 高德公交规划 | OpenTripPlanner + 可用 GTFS | 按城市与日期核对覆盖 |
| 距离时间矩阵 | 受支持的距离接口或有限次路由查询 | ORS Matrix / OSRM Table | 各模式声明能力 |
| 天气 | 高德天气或 Open-Meteo | Open-Meteo 托管或自建 | 可选，超出预报范围不虚构 |
| 语言模型 | 用户配置服务 | Ollama + 本地权重 | 协议适配，不依赖某个付费模型 |
| 营业开放预约 | 景点官方信息和用户确认 | 无完整统一免费源 | 附来源和获取时点 |
| 票务住宿查询 | 途牛等授权旅游服务 | 地图和 OSM 不能提供实时库存 | 首版预留只读适配，无账户时人工补充 |
| 美团本地生活 | 美团生态开放平台 | 不属于开放地图数据 | 申请合作后评估，不作为免费通用评价库 |

## 高德免费条件

官方现行计费页为个人认证开发者列出以下月配额，按类别共享，不能逐接口相加：

| 类别 | 月配额 | QPS |
| --- | --- | --- |
| 基础 LBS，含路线与编码等 | 150,000 次 | 3 |
| 基础搜索，含 POI 与输入提示等 | 5,000 次 | 3 |
| 基础地图定位，含 JS 图面初始化等 | 1,500,000 次 | 10 |
| 天气预报 | 5,000 次 | 3 |

超额基础 LBS 和搜索基础单价为 30 元每万次，地图定位为 3 元每万次，分档与其他条件见 [官方计费页](https://lbs.amap.com/pages/base_service_price)。

服务升级页注明，非商业目的个人等账户的免费月配额有自注册认证起 1 年的条件。商业使用涉及技术服务许可，不能仅凭配额表判断永久免费；旧 FAQ 的日额度不作为预算依据。[服务升级](https://developer.amap.com/upgrade)、[授权说明](https://lbs.amap.com/faq/advisory/authorization/43168)

分别申请 JS API Key 与后端 Web 服务 Key。JS Key 在浏览器可见，应限制域名；Web 服务 Key 仅存后端。生产环境优先使用官方安全代理方式，不把 JS 安全密钥打入前端包。[JS 安全配置](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)

## 高德接口入口

| 用途 | 接口 |
| --- | --- |
| 地理和逆地理编码 | GET https://restapi.amap.com/v3/geocode/geo 与 /v3/geocode/regeo |
| POI 关键词、周边、详情 | GET https://restapi.amap.com/v5/place/text、/v5/place/around、/v5/place/detail |
| 驾车、步行、骑行 | GET https://restapi.amap.com/v5/direction/driving、/v5/direction/walking、/v5/direction/bicycling |
| 公交 | GET https://restapi.amap.com/v5/direction/transit/integrated |
| 输入提示 | GET https://restapi.amap.com/v3/assistant/inputtips |
| 天气 | GET https://restapi.amap.com/v3/weather/weatherInfo |

接入依据：[POI 2.0](https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch)、[路线 2.0](https://lbs.amap.com/api/webservice/guide/api/newroute)。需核对参数与可选返回字段；部分时间、费用、折线需要 show_fields。公交需城市信息与适当的日期时刻参数，价格为估算而非订单报价。HTTP 200 也可能是业务失败，检查 status 和 infocode。

## 开源和公共服务

| 方案 | 能力 | 限制与采用方式 |
| --- | --- | --- |
| OSM 数据及公共瓦片 | 开放地图数据、栅格底图 | 公共瓦片需署名和缓存，禁止批量下载、离线预取，无 SLA；生产选择有相应用途许可的服务或自建 |
| Photon | 开源搜索、逆编码、输入提示 | 可自建；演示实例可限流或封禁，无可用性保证 |
| Nominatim | 开源编码，可自建 | 公共实例全应用最多 1 请求每秒；禁止自动补全、系统抽取 POI；还有通用生成平台限制，首版不默认启用 |
| Overpass | 按区域类别查询 OSM | 公共实例共享资源，可能排队或拒绝；限制区域和结果量，规模化导入区域数据或自建 |
| openrouteservice | 道路路线、时间距离矩阵 | 有免费托管计划及开源自建；当前计划页跳转到 HeiGIT 账户页，本次无法读取具体额度，不沿用旧的 2,000 / 500 次数字 |
| OSRM | Route、Table 等道路服务 | profile 在预处理部署阶段选择，不是改 URL 就能切任意方式；不能当成有实时交通与公交的服务 |
| OpenTripPlanner | 多方式公交规划 | 需要可用且更新的 OSM / GTFS，软件免费不代表运营数据齐全 |

官方依据：[OSM 瓦片政策](https://operations.osmfoundation.org/policies/tiles/)、[Photon](https://github.com/komoot/photon)、[Nominatim 公共服务政策](https://operations.osmfoundation.org/policies/nominatim/)、[Overpass 公共资源说明](https://dev.overpass-api.de/overpass-doc/en/preface/commons.html)、[ORS 计划](https://openrouteservice.org/plans/)、[ORS 路线](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/)、[ORS 矩阵](https://giscience.github.io/openrouteservice/api-reference/endpoints/matrix/)、[OSRM API](https://project-osrm.org/docs/v5.24.0/api/)、[OpenTripPlanner](https://www.opentripplanner.org/)。

OSM 的 ODbL 数据许可与代码许可分别处理，保留来源与署名，涉及数据库再分发需核实相应义务。[OSM 许可 FAQ](https://osmfoundation.org/wiki/Licence_and_Legal_FAQ)

## 天气与模型

Open-Meteo 免费托管 API 面向非商业用途，当前限制每分钟 600、每小时 5,000、每天 10,000、每月 300,000 次，无免费可用性保证；复杂查询可能按多个调用计。商业部署需适合的订阅或其他部署方案。[官方定价](https://open-meteo.com/en/pricing)

天气入口为 https://api.open-meteo.com/v1/forecast 。仅查询预报支持的范围，远期行程使用历史或季节信息时明确标签。

Ollama 本地 API 为 http://localhost:11434/api ，另有 OpenAI 兼容入口。接入前验证所选模型的工具调用与结构化输出，许可证随具体权重核实。[Ollama API](https://docs.ollama.com/api/introduction)

## 真实数据缺口

餐厅排队、儿童座椅、母婴室、轮椅通行、台阶和电梯运行状态等，并不由普通 POI API 完整保证。缺失时标为未知，给出官方核实入口。休息可以是已落实地点，也可以是待落实的时间块，两者明确区分。

不将点评和票务平台受限页面、未授权接口作为长期依赖。铁路余票、机票报价、酒店库存通过途牛等授权服务的独立适配器提供；未配置时返回缺失状态。

## 应用调用预算

设计假设：每次规划约 8 次搜索、15 次路线或编码、2 次天气，则搜索月额度 5,000 次约支持 625 次这种规划，输入提示、详情与重试仍会额外消耗。该数字不是平台承诺。

搜索通常先成为瓶颈。初始每轮限制搜索 8、路线 20、详情 10、天气 2 次，再按实测日志调整；同时遵守各类别共享 QPS 与账号余量。查询按需触发，达到预算先返回已有结果，不静默升级付费。缓存服从各供应商政策。

## 餐饮景点与铁路服务补充

高德 POI 2.0 的 business 扩展可提供部分营业时段、电话、美食标签、评分和人均消费，字段可能为空。cost 不能直接等同景点门票或指定日订单价格。相关能力与推荐流程见 [专题设计](06-discovery-and-travel-services.md)。

途牛已提供面向 Agent 的车次、门票、酒店和机票接口；公开文档当前列明所有 Key 共享每分钟 5 次、每天 50 次，最多创建 2 个 Key。该限制不是项目可自行放大的并发参数，也不足以证明永久免费或可任意再分发。门票起价必须标注“起”，不能当作指定出游日实价。[途牛限制](https://open.tuniu.com/mcp/docs/guide/ratelimit.html)、[门票接口](https://open.tuniu.com/mcp/docs/apidoc/mcp/ticketMCP.html)

美团生态平台公开流程包括企业信息、合作申请与商务对接，不能将其宣传的服务覆盖理解为个人可免费查询全站店铺和评价。[官方接入流程](https://openapi.meituan.com/)


## 2026-12-01 铁路与航班查询补充（0.9）

当前约束：优先免费 / 试用，不购买付费服务。没有可以承诺长期免费、免 Key 且同时覆盖国内实时铁路余票与机票报价的已验证接口。

| 数据源 | 核查结果 | 当前选择 |
| --- | --- | --- |
| [飞常准 Tripmatch](https://ai.variflight.com/zh/docs/tripmatch) | 一个 Key 支持车次、航班、参考票价；新用户 50 元赠送额度，按工具积分消耗 | 已实现可配置的只读适配器，默认关闭；用户申请未充值试用账号后启用 |
| [途牛开放平台](https://open.tuniu.com/mcp/docs/guide/ratelimit.html) | 公开车次 / 机票工具，手机号会员关联；5 次 / 分钟、50 次 / 天、最多 2 Key；公开限额不等于已确认长期免费授权 | 保留候选，不在未确认账号授权条件时自动调用 |
| [聚合铁路 817](https://www.juhe.cn/docs/api/id/817)、[航班 818](https://www.juhe.cn/docs/api/id/818) | 现有独立数据产品，需对应服务 Key 和额度；旧铁路接口 22 已停用 | 不作为本版付费备用，不购买 |
| [12306 车站目录](https://kyfw.12306.cn/otn/resources/js/framework/station_name.js) | 官方公开车站名与站码资源，可用于名称归一；不是票务查询授权 | 仅使用车站目录与官方查票入口。本次普通公开余票请求返回 HTML，未尝试绕过验证 |
| [OurAirports 目录](https://ourairports.com/data/) | 机场位置 / IATA 数据，不能证明存在运营航线 | 用于临近机场发现和机场别名去重，地图与道路采用高德返回坐标 |

配置方法及限额见 [README 0.9](../README.md#09-已保存偏好站点去重与试用票务)。不将未知票价写成 0，票价按查询时的单人参考值展示，税费、余票、儿童票和行李条件仍需复核。真实班次用时不替代整个门到门旅程；跨市机场方案单独计算地面交通、候车 / 候机与到达接驳。未核实班次保留粗估标签，不能认定已存在直达服务。
