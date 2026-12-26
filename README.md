# tg-checkin-web · Telegram 群签到

用自己的 Telegram 账号，每天定时向指定群发送一句话或一条命令。可以直接发到群里，也可以回复一条固定消息。网页后台支持为不同群分别设置时间、编辑内容、暂停任务和查看当天的发送状态。

**有域名，推荐用 HTTPS。** 部署后直接用手机浏览器管理，关闭浏览器也会按时签到。只想先试用，可以在电脑上运行。首次请用自己的测试群验证，并遵守 [Telegram API 使用条款](https://core.telegram.org/api/terms)和群规。

| 方式 | 适合谁 | 访问入口 |
| --- | --- | --- |
| [① 自定义域名 + 自动 HTTPS](#domain) | 有域名和独立 VPS，希望自动申请、续签证书 | `https://你的域名` |
| [② 已有网站反向代理](#proxy) | 已用 Nginx、宝塔或 1Panel 管理 HTTPS | `https://你的域名` |
| [③ SSH 隧道](#ssh) | 没有域名或不想公开后台 | 本地转发后访问 `http://127.0.0.1:8765/` |
| [④ 本机运行](#local) | Windows、macOS、Linux 电脑试用 | 启动器生成的本机网址 |
| [⑤ 命令行](#cli) | 希望用配置文件管理群列表 | 终端 |

[首次登录](#login) · [添加签到任务](#first) · [更新与排错](#ops) · [VPS 详细配置](VPS.md)

> **账号安全**　每个实例供一个人、一个 Telegram 账号使用。请自行部署，勿分享管理员密码、API Hash、二维码、验证码、两步验证密码或会话文件。公网模式会向所有人显示认证入口，务必保留强密码和 HTTPS。所有 VPS 方式均无需开放 8765 端口。

## VPS 安装准备（方式 ① 至 ③）

准备能连接 Telegram 的 Linux VPS，安装 Git、Docker Engine 和 Docker Compose v2。执行 `docker info` 和 `docker compose version` 确认 Docker 可用。首次安装时，在 VPS 上执行以下命令。已安装的用户直接进入原目录，无需重新克隆。

```sh
git clone https://github.com/yvhooom-uk/tg-checkin-web.git && cd tg-checkin-web
```

以下三种方式**任选一种**，都在项目目录执行。

<a id="domain"></a>
### ① 自定义域名 + 自动 HTTPS（推荐）

1. 给自己的子域名添加 A 记录，指向 VPS 公网 IPv4。Cloudflare 选择「仅 DNS」灰云。若有 AAAA 记录，请确认 IPv6 也能访问这台服务器。
2. 确保服务器和云防火墙放行 TCP 80、443，且端口空闲。需要 `ss` 和 `curl`。如果端口已由网站面板占用，选方式 ②。
3. 运行以下命令，按提示输入自己的域名，例如 `checkin.example.com`。不要输入协议、端口或路径。

```sh
sh enable-https.sh
```

也可以直接运行 `sh enable-https.sh checkin.example.com`，请先替换示例域名。脚本会部署后台和 Caddy，配置证书自动申请与续期。等到「HTTPS 已就绪」后，用手机打开脚本显示的网址。若有证书警告，请停止登录并检查 DNS 和防火墙。

<a id="proxy"></a>
### ② 已有 Nginx、宝塔或 1Panel

为独立子域名配置 DNS 和 HTTPS 证书。在新安装的项目目录将示例域名换成自己的域名。已有 `.env` 时手动编辑，保留其他配置。

```sh
(set -C; echo 'TG_DOMAIN=checkin.example.com' > .env) && sh deploy.sh
```

用同一台机器上的反向代理转发到 `http://127.0.0.1:8765`，保留原始 Host，设置 `X-Forwarded-Proto: https`。参见 [Nginx 配置与模式切换](VPS.md)。不要同时启用内置 Caddy。

<a id="ssh"></a>
### ③ SSH 隧道（无域名）

在 VPS 项目目录执行 `sh deploy.sh`。然后在自己的电脑上运行下面的命令，把用户名和服务器地址替换成实际值。

```sh
ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 user@server.example.com
```

保持连接，在自己的浏览器打开 <http://127.0.0.1:8765/>。也可以按 [手机 SSH 转发说明](VPS.md) 设置。断开 SSH 后，服务器上的任务会继续运行。

### 三种 VPS 方式如何登录

后台用户名为 `admin`。在 VPS 项目目录运行以下命令查看自动生成的密码，登录后继续[连接 Telegram](#login)。

```sh
docker compose exec checkin cat /app/private/admin.txt
```

<a id="local"></a>
## ④ 本机启动

准备 Python 3.11 或更高版本、能连接 Telegram 的网络，以及一部已登录 Telegram 的手机。从 GitHub 的 **Code → Download ZIP** 下载并解压，或用 Git 克隆仓库。

| 系统 | 操作 |
| --- | --- |
| Windows | 安装 Python 时勾选 **Add Python to PATH**，双击 `Start.bat` |
| macOS / Linux | 确认 `python3 --version` 为 3.11 或更高版本，在项目目录运行 `sh Start.command` |

启动器会创建虚拟环境并安装依赖。浏览器没有自动打开时，复制终端显示的完整地址到**同一台电脑**的浏览器。地址带随机路径，每次启动会变化。保持终端运行，然后跳到[首次登录](#login)。

本机模式不需要 Docker、域名或后台密码。关闭浏览器不会停止任务，退出程序、电脑休眠或关机都会影响签到。

<a id="login"></a>
## 首次登录

1. 在 [Telegram 官方开发者页面](https://my.telegram.org/apps) 用自己的手机号登录，进入 **Development Tools**。网站登录验证码只填在官方页面。
2. 如果已有应用，直接查看应用信息。首次创建可填写标题 `CloudCheckin`、简称 `cloudcheckin2026`，平台选「机器人/服务器」，网址可留空。简称被占用时换成自己的字母数字组合。
3. 回到**自己部署的后台**，填入下面两个字段，点击「继续登录」。

   | 后台字段 | Telegram 应用页面 | 格式 |
   | --- | --- | --- |
   | API ID | App api_id | 纯数字 |
   | API Hash | App api_hash | 32 位十六进制字符串 |

4. 在另一块可信屏幕上显示后台二维码，用手机 Telegram 打开「设置 → 设备 → 连接桌面设备」扫码。如果开启了两步验证，在自己的后台输入密码。
5. 进入任务列表后，核对顶部的账号 ID 和时区。后续启动会复用已保存的会话。

只有一部手机时，首次扫码还需要另一块屏幕展示二维码。当前版本没有手机号验证码登录入口，也不接受 Bot Token 或第三方取卡链接。

<a id="first"></a>
## 第一次签到

先选一个自己能发言的测试群。**启用时如果已过当天的设定时间，程序会补发当天的消息。** 建议第一次把时间设在页面所示时区的几分钟后。

| 表单项 | 示例 | 填写方法 |
| --- | --- | --- |
| 群 ID | `-1001234567890` | 从列表选群最稳妥。手动填写时保留负号，换成真实群 ID |
| 群内发送内容 | `签到` | 填群里要求的原文，例如 `/checkin`。每次只发一条 |
| 回复消息 ID | 留空或 `42` | 留空直接发到群里。引用固定消息时，填该群消息链接末尾的数字，例如 `https://t.me/c/1234567890/42` 中的 `42` |
| 每日时间 | `09:00` | 24 小时制，默认时区为北京时间（Asia/Shanghai） |

点击 **保存并暂停**，核对群名、内容和时间，再点 **启用**。到点后点击 **刷新状态**，并到 Telegram 群内查看实际消息及机器人回复。

- 同一账号每群一个任务。重复保存相同群 ID 会覆盖原设置，编辑后需重新启用。
- 每个群每个自然日最多尝试一次。重启、删除后重建任务或修改时间，都不会清除当天记录。不会补发昨天的消息。
- 指定回复的消息无法读取时，本次发送会跳过。程序不会改成直接发言。
- 支持定时文本与命令。暂不支持关键词触发、点击按钮、处理验证码或判断群机器人是否确认签到。

<a id="ops"></a>
## 维护与排错

如果此前使用旧仓库名克隆了公开版，在原项目目录执行一次以下命令。保留原目录名，以便继续使用原有 Docker 数据卷和更新命令。

```sh
git remote set-url origin https://github.com/yvhooom-uk/tg-checkin-web.git
```

通过 Git 和 `sh deploy.sh` 部署后，使用原部署账号在任意目录执行：

```sh
tg-update
```

它会以快进方式拉取代码、重新构建并检查后台响应。保留原项目目录和 Docker 数据卷。ZIP 安装没有 Git 历史，需自行更新源码。

以下 Docker 命令在项目目录执行：

| 目的 | 命令 |
| --- | --- |
| 查看容器状态 | `docker compose ps` |
| 查看最近日志 | `docker compose logs --tail=80 checkin` |
| 重启并刷新群列表 | `docker compose restart checkin` |
| 暂停服务 / 恢复服务 | `docker compose stop` / `docker compose start` |

| 遇到的问题 | 处理方式 |
| --- | --- |
| 找不到 `tg-update` | 在仓库目录运行 `git pull --ff-only && sh deploy.sh`。确认 PATH 包含 `~/.local/bin`，root 用户检查 `/usr/local/bin` |
| 浏览器打不开 | 本机模式用终端完整网址。域名方式检查 DNS 和证书。SSH 模式确认转发在线，地址用 `127.0.0.1`，端口为 `8765` |
| 提示填写数字 ID 和 Hash | 核对官方应用页面的两个字段，去掉多余空格。手机号、群 ID 和网站验证码都不适用 |
| 刚加入的群不显示 | 重启程序或容器，检查登录账号。列表仅显示已加入的群 |
| 已发送但没有积分 | 「已发送」只表示 Telegram 接收了消息。检查群规定的命令、时间和回复目标 |
| 显示「未确认」或长期停在 `pending` | 发送前已记录本次尝试。检查群内实际消息和日志，程序当天不会自动重试 |
| 提示限流 | 按页面提示等待，再重新连接。不要反复重启或连续发送 |

### 数据与隐私

本机数据位于 `private/`，Docker 数据位于 Compose 的 `state` 卷，挂载为 `/app/private`。其中包括 Telegram 会话、任务数据库和可能保存的 API 信息，服务器模式还包含后台密码。**不要提交这些文件、公开备份或运行 `docker compose down -v` 清理服务**，该命令会删除数据卷。

如怀疑会话泄露，请立即在手机 Telegram 的「设置 → 设备」中终止对应会话。停止容器或关闭浏览器不会撤销 Telegram 授权。提交 Issue 时请先遮盖账号、群信息、链接中的令牌和登录凭据。

<a id="cli"></a>
## ⑤ 命令行模式

网页用户可跳过本节。命令行模式使用 `config.toml` 中的群列表，所有群共用一个时间。网页任务独立保存在数据库中。两个模式共用本地会话和发送记录，请避免同时运行。

在 Python 3.11+ 虚拟环境中执行 `python -m pip install -r requirements.txt`。复制 [config.example.toml](config.example.toml) 为 `config.toml`，填入自己的 API ID 和 API Hash，然后逐步执行：

1. `python checkin.py login` — 在本机扫码登录，查看群名和群 ID。如有两步验证，在终端输入密码。
2. 替换示例群 ID 和消息。每个群对应一个 `[[groups]]` 段。
3. `python checkin.py preview` — 仅预览，核对目标和内容。
4. `python checkin.py run` — 开始定时发送。按 Ctrl+C 停止，修改配置后需重启。

### 开发与测试

在已安装依赖的虚拟环境运行 `python -m unittest`。测试使用模拟 Telegram 客户端和本地临时端口，不会向真实群发消息。反馈问题时请附操作系统、安装方式、复现步骤和脱敏后的报错。
