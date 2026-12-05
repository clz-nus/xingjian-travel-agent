# 出行规划接口与事件契约

以下是待实现的 v1 协议草案，路径不代表已有服务。先用样例打通交互，再固化正式 JSON Schema 并生成前端类型。

## REST 接口

| 方法与路径 | 职责 |
| --- | --- |
| GET /api/v1/capabilities | 返回已配置供应商与交通能力，不返回密钥 |
| POST /api/v1/conversations | 新建会话与初始需求 |
| GET /api/v1/conversations/{id} | 恢复消息、需求、行程和版本 |
| POST /api/v1/conversations/{id}/turns | 提交文本和引用，创建任务并返回 turn ID |
| GET /api/v1/turns/{id}/events | SSE 获取进度、文本和结构化事件 |
| POST /api/v1/turns/{id}/cancel | 停止生成，保留已提交版本 |
| GET /api/v1/places/search | 城市或区域及类别检索，显式标记坐标系 |
| GET /api/v1/places/{id} | 查询已解析地点的详情 |
| POST /api/v1/routes/compare | 按日期时刻比较可用方式 |
| GET /api/v1/itineraries/{id} | 获取最新或指定修订 |
| POST /api/v1/itineraries/{id}/revisions | 提交增删改序和偏好变更 |
| POST /api/v1/itineraries/{id}/restore | 从历史内容创建新的递增修订 |

首版默认只监听本机；开放公网前增加认证、归属检查、TLS 与 CORS 白名单。

## 对象引用

地图和聊天共享服务端内部 ID。地点引用带 kind=place、ref_id 和 snapshot_id；路线引用另外带 itinerary_id、revision、leg_id。后端验证引用存在及访问权限，并从快照读取事实，不信任前端传来的名称与坐标覆盖。

自定义位置带 kind=location、显式坐标系、经纬度和用户标签，后端校验范围；它不等于经过验证的 POI。引用加入草稿时不触发服务端生成。

contracts/chat-turn.example.json 使用假 ID 演示地点引用，不依赖真实供应商。

## 提交与版本

请求带 client_request_id 幂等键和 expected_revision；没有计划时版本为 0。相同键和相同请求返回同一任务，同键不同内容拒绝。

同一会话最多运行一个可修改计划的任务，取消旧任务或明确拒绝新任务。只读 POI 查询可并行但受额度限制。提交期望版本为 2、当前为 3 时返回 409 与当前修订号。

任务发布前再次比较版本，原子保存计划、新修订号、变更摘要和发布事件。旧任务后到的工具结果不能覆盖新版本。恢复历史内容创建更高修订号，不让版本数字倒退。

首版单进程后台任务可驻留内存；重启时将遗留 running 标为 interrupted，不承诺自动续跑。

## SSE 事件

每条事件包含 event_id、turn_id、conversation_id、sequence、base_revision、type、payload。序号在任务内递增，客户端按 ID 去重；通过 Last-Event-ID 补读保留窗口内事件，窗口过期重新获取快照。

| 类型 | 职责 |
| --- | --- |
| turn.started | 任务开始 |
| assistant.text.delta | 追加文本，不直接改计划 |
| requirement.updated | 需求与可见假设更新 |
| places.upserted | 更新地点与证据 |
| itinerary.preview | 未提交的候选，独立预览图层 |
| itinerary.committed | 原子保存的新版本和计划快照 |
| map.updated | 发布已提交版本的图层 |
| clarification.required | 等待关键输入并结束本轮，下一轮继续 |
| turn.warning | 部分工具失败或数据缺失 |
| turn.failed | 原因和可重试属性 |
| turn.completed | 本轮终态与最终修订号 |

contracts/stream-events.example.json 是事件对象数组；线上通过 SSE 的 id、event、data 字段传输，每条以空行结尾，另发心跳。断开连接不等于取消任务，取消使用单独接口。

地图只消费当前修订的已提交图层。预览不能冒充保存结果，旧事件不得覆盖新状态。

## 数据质量和错误

距离米、时长秒、金额整数分；日期时间使用带偏移的 ISO 8601，另存出行地时区。未知字段为 null，零表示确认的零值。

错误包含 code、message、retryable、request_id 与可选 details。典型代码：PROVIDER_NOT_CONFIGURED、PROVIDER_RATE_LIMITED、NO_ROUTE、UNSUPPORTED_MODE、STALE_REVISION、CONSTRAINT_CONFLICT、QUOTA_EXCEEDED。

约束冲突说明受影响站点与条件，例如“加入该点会使返程晚于 18:00”。缺少营业或无障碍证据应为 unknown，不冒充已核实。错误不能泄露供应商密钥和敏感原文。
