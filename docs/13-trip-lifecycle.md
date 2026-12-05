# 自由规划与旅行生命周期（0.4.0）

## 数据与模型

trip_brief 是行前调查及后续修改的唯一偏好对象；stop_settings 按地点保存 day、minutes、not_before、transport、kind、source 和 note。active_day 只代表当前查看天，不改变路线内容。plan.days 分别保存每天站点、路段、日期和 assessment，根层保留兼容字段。

current_memory 每次读取和保存均由当前状态重建，memory_revision 跟随修订号。模型上下文不再注入原始历史聊天或旧 planning_notes；当前快照包含有效偏好、日程、用餐、地图焦点、归档来源与天气。保留聊天记录供界面追溯，不等于继续执行旧指令。

初始游玩时长由 duration_estimator.py 处理：已有 average_visit_minutes 资料 → mini 模型 → 明示类别估算。普通更新保留用户时长；偏好改变时可重新估算非用户指定的时长。模型 JSON 中未填写字段的 null 与缺省值在解析边界兼容。

## 负荷与换天

按每日活动 / 用餐、路段、缓冲、步行时间、站点数、节奏和同行情况评价。接近排满或过载时写入聊天，按输入指纹去重，查看图片不会重复发送。

过载只是提示，不丢弃编辑；用户可确认保留，或者接受移动末段游览点到下一天的建议。增加一天也需接受。站点 / 偏好 / 路线改变后旧负荷确认失效，重新评价。

## 归档、引用与导出

SQLite trip_archives 存放独立快照。引用建立新会话，复制路线和偏好、保留来源 ID、清空日期和天气、重新打开调查；不复制旧聊天。

Markdown / JSON 导出包含计划和来源。聊天下载链接绑定修订，计划改变后要求重新导出，避免悄悄下载另一版。归档导出始终指向不变快照。

## 天气与周边

Open-Meteo 预报无需新 Key，按日期提供最长 16 天数据；超期 / 历史日期 / 网络故障给出明确状态。高德 GCJ-02 坐标近似转换为 WGS84 后用于城市尺度天气网格；30 分钟缓存保留实际获取时间。展示来源和针对降雨、炎热、低温、风力及同行情况的建议。

选中地点后按中心检索少量附近餐饮和景点；不改候选检索历史，不自动加入行程。改饮食或同行偏好后旧推荐失效。地图叠加推荐后仍聚焦选中点。

少量已核对的深圳公园介绍和票价位于 backend/app/resources/place_guides.json；精准匹配名称、城市和位置，并带核对日期与来源。门票超过 30 天后降为待核实。其他地点优先用高德详情、可匹配百科和攻略检索入口，不伪装为全量票务能力。

## 主要接口

| 接口 | 用途 |
| --- | --- |
| POST /conversations | 新建，可带 reference_archive_id |
| POST /conversations/{sid}/revisions | 统一修改 profile、stop_ids、stop_settings、brief_patch、active_day |
| POST /conversations/{sid}/active-day | 切换查看天 |
| POST /conversations/{sid}/day-load | 接受负荷或换天建议 |
| POST /conversations/{sid}/weather | 刷新分日天气 |
| POST /conversations/{sid}/recommendations/{pid} | 获取选中地点周边 |
| POST /conversations/{sid}/archive | 独立归档 |
| GET /archives 和 /archives/{id} | 归档列表和快照 |
| GET /conversations/{sid}/export | Markdown / JSON 当前行程 |
| GET /archives/{id}/export | Markdown / JSON 归档 |

以上路径均位于 /api/v1。协议为 ui_protocol=4，浏览器仍保留兼容的会话选择命名空间，不删除旧记录。

## 验证与范围

测试覆盖调查持久化、复合修改、多日独立路线、初始时长来源、负荷确认、过载换天、历史记忆隔离、归档不可变、导出引用、天气边界、地图推荐更新后保持焦点，以及旧会话恢复。生产构建 DOM 交互不能替代真实浏览器的视觉检查。

当前支持 1–14 天、64 个不同地点、每天最多 16 个。尚不支持同一地点的多次独立到访、公交 / 铁路实时查询、精确预算优化、住宿往返时间和订单交易。已记录住处区域不会冒充已计算住处接驳。参考资料不保证覆盖每个地点的门票、宠物准入或无障碍设施。

资料：[高德地点检索](https://lbs.amap.com/api/webservice/guide/api/newpoisearch)、[Open-Meteo 文档](https://open-meteo.com/en/docs)、[MediaWiki 页面资料](https://www.mediawiki.org/wiki/API:Page_info_in_search_results/en)。
2026-11-30 核验：56 项后端测试通过；生产构建的启动恢复、自由编辑、调查、多日、天气、聚焦、归档引用交互通过；12 份现存会话恢复通过。真实 gpt-4.1-mini 联调完成三日分配、最新预算与饮食偏好，并获取三天 Open-Meteo 预报。8000 已运行 0.4.0 / ui_protocol=4，新资源、原行程和 Markdown / JSON 导出 HTTP 核验通过。Windows 浏览器自动化仍未能初始化，未将 DOM 核验表述为实际浏览器视觉验收。