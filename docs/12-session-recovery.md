# 会话恢复与缓存隔离

本次按股票 Agent 的服务端会话列表、显式恢复、协议检查和资源重新验证方式处理出行项目。

## 启动与历史

后端提供稳定的 storage_id 和 ui_protocol。浏览器当前会话指针使用 xingjian:ui3:{storage_id}:active-session，旧 travel-session 指针不再参与自动恢复。窗口布局使用新的 xingjian:ui3:layout 命名。

启动时先请求后端能力和历史列表，只有属于当前数据库且可恢复的会话才会继续加载。首次升级打开新工作区；旧行程完整保留，顶部“历史行程”从服务端读取并显式恢复。不缓存整份会话到 localStorage。

当前数据库的 5 份保存记录均完成恢复与页面切换测试，未删除原始记录。

## 缓存

页面、脚本、样式及会话接口要求重新验证或不缓存，前端请求明确指定 no-store。Vite 的资源文件仍带内容哈希。启动脚本在源文件晚于构建结果时自动重建，构建失败不启动旧版本。

前端要求 ui_protocol=3 并确认 app=travel-agent；连接旧服务或错误服务时显示提示，不强行用错误结构渲染。

## 故障恢复

地图组件有独立错误边界，地图 SDK 失败只影响地图区域，聊天和行程不随之退出。完整工作区失败时可以打开新工作区，或先关闭地图进入。

错误记录带诊断编号并保存在本机 SQLite 的独立诊断表。只记录错误与组件调用栈，不记录会话正文；凭据在保存前脱敏。

本机访问 /api/v1/ui-errors 可查看最近记录，/api/v1/conversations 返回历史摘要。

## 使用

当前 8000 服务已经重启到修复版本，直接访问 http://127.0.0.1:8000/?fresh=1 。fresh 只开启新工作区，不删除历史；启动后自动移除该 URL 参数。

如需先不加载地图，访问 http://127.0.0.1:8000/?fresh=1&map=off ，再从历史入口恢复。

验证命令：

~~~powershell
Set-Location '<项目根目录>'
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm.cmd run test:ui
Set-Location ..
.\.venv\Scripts\python.exe scripts\saved_ui_fixtures.py | node frontend\scripts\check-saved-ui.mjs
~~~

测试覆盖生产前端的 DOM 启动、旧字段、存储阻止、地图错误、坏布局、错误协议、旧会话指针，以及实际保存记录。UI 自动化工具仍无法初始化，因此没有声称完成真实浏览器视觉验收。

## 端口占用与重复启动

启动脚本会识别当前项目虚拟环境启动的服务。每次执行 `scripts/start.ps1` 默认重启当前项目已有服务；没有服务时正常启动。原来的 `-Restart` 参数仍兼容。若希望复用已有服务，可显式传入 `-Restart:$false`。重启前先完成必要的前端构建，避免构建失败中断现有服务。其他程序占用端口时不会终止该程序，可用 `scripts/start.ps1 -Port 8010` 更换端口。
## 自动滚动导致的页面崩溃

实际页面错误记录中出现 `v is not a function`，调用栈位于 React 副作用清理阶段。聊天自动滚动副作用此前直接返回 `scrollIntoView()` 的结果；当该方法返回 Promise 时，React 会将其当作清理函数。现在使用函数块执行滚动，不返回浏览器方法的结果。新增 `scroll-promise` 生产构建回归场景，修复前复现同名异常，修复后通过。现有历史行程仍保留。