# 邀请别人通过链接测试「行间」

## 临时链接

在项目目录执行同一条命令即可启动或复用分享服务：

    powershell -ExecutionPolicy Bypass -File .\scripts\share.ps1

命令会打印一条 HTTPS 邀请链接。测试者点开链接即可使用。脚本自动读取 localhost.run 当前域名，使用本机 8011 端口和独立数据库 `data/preview/link-share.db`。网址轮换后，试用服务自动接受新的域名。再次运行同一条命令会打印新链接，已发出的旧地址需要替换。电脑和后台进程需要保持在线。

## 固定域名

使用独立测试实例，加 Cloudflare Tunnel 和 Access 邮箱白名单。测试者用浏览器打开 HTTPS 链接、验证邮箱，然后就能使用，模型、地图和搜索由运行实例的机器提供。需要一个接入 Cloudflare 的域名。这套方式适合邀请少量测试者，启动实例的机器和隧道都需要在线。

当前应用按实例共享行程、收藏和个人资料。每个测试者分配独立子域名、不同的端口、不同的 Tester 标识及 Access 邮箱规则，就能各自操作自己的测试数据。同一个地址只用于明确要共享测试数据的人。测试实例锁定服务器的 API 设置。

1. 在项目目录运行。把子域名和 Tester 替换为你的值。此示例把数据库放在 `data/preview/tester-a.db`。

   ```powershell
   Set-Location '<项目根目录>'
   powershell -ExecutionPolicy Bypass -File .\scripts\start-preview.ps1 -PublicHost tester-a.example.com -Tester tester-a -Port 8010
   ```

2. 在 Cloudflare Zero Trust 先创建该主机名对应的 Access 自托管应用，允许指定测试邮箱，启用邮箱一次性验证码。再创建 Tunnel，将同一个主机名映射到 `http://127.0.0.1:8010`，并打开 Protect with Access。登录 Cloudflare 的人负责这一步。[Access 自托管应用](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/) · [Tunnel 配置](https://developers.cloudflare.com/tunnel/get-started/)
3. 高德网页 Key 如果启用了域名白名单，把测试子域名加入白名单。服务端高德 Key、模型 Key、Tavily 等配置保留在运行实例的环境中。建议为试用配置单独的提供方额度，便于看清测试消耗。
4. 分享前先用无痕窗口验证未登录会要求验证邮箱。用受邀邮箱登录后，新建行程、查看地图、发一条聊天，确认流式回复能完成。然后把 HTTPS 地址发给受邀测试者。大陆网络上的体验以测试者所在地实际打开为准。
5. 结束测试时停掉该实例及对应隧道或撤销该地址的访问权限。需要让链接长期在线时，可把同一套 FastAPI 和前端构建搬到常在线的主机，并给测试数据库挂持久存储。若要用一个链接支持多个互相隔离的用户，再接登录与按用户读写行程。

本地主页面继续用 `http://127.0.0.1:8000`。目前已准备独立测试实例的本地入口，对外域名与隧道需由有权限管理这些资源的人配置。
