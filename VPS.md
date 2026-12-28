# VPS 访问与维护

首次安装推荐按 [README](README.md) 运行交互向导，默认目录为 `~/tg-checkin-web`。以下命令均在原项目目录执行。所有示例中的 `checkin.example.com` 都需要替换成你自己的域名。只运行一个签到实例。

## 自定义域名与自动证书

先按 [Cloudflare DNS 填写示例](README.md#cf-dns) 添加记录并确认解析结果。

`sh enable-https.sh checkin.example.com` 会将域名和 `COMPOSE_PROFILES=https` 写入本地 `.env`。再次运行可以更换域名，先确认新域名解析正确。证书由 Caddy 保存在 Docker 卷中。不要提交 `.env`。

- 验证公网访问时用手机移动网络打开 HTTPS 地址。脚本的本机检测验证证书及后台 401 认证响应，无法确认云防火墙是否允许外部访问。
- 若证书未就绪，检查 `docker compose logs --tail=60 caddy`、DNS A/AAAA 记录和 TCP 80、443。不要绕过浏览器证书警告。
- 旧版固定域名安装直接执行 `tg-update`。若检测到原版 .env、旧 Caddy 容器且更新前的本地版本包含固定域名，会自动迁移。浅克隆或迁移失败时，进入原项目目录执行 `sh enable-https.sh 你的域名`。
- 切换到其他方式前执行 `docker compose --profile https stop caddy`，从 `.env` 删除 `COMPOSE_PROFILES=https`。只用 SSH 时同时删除 `TG_DOMAIN`，然后运行 `sh deploy.sh`。

## 自备 HTTPS 反向代理

在 `.env` 中设置 `TG_DOMAIN=checkin.example.com`，不要开启 https 配置档。运行 `sh deploy.sh`。在宿主机 Nginx 对应域名的 HTTPS server 块中使用下列配置。仅在 TLS 入口设置转发协议，HTTP 入口应重定向到 HTTPS。

```nginx
location / {
    proxy_pass http://127.0.0.1:8765;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

保持浏览器原始 Origin 和 Authorization 请求头，勿启用代理缓存或额外的 Basic Auth。使用独立子域名根路径。若代理也运行在隔离的容器里，127.0.0.1 指向代理容器自身，可使用宿主机网络的代理或改用内置 Caddy。不要直接把后台端口发布到公网。

若访问返回 403，检查域名与 `.env` 是否一致、代理是否传递以上请求头。修改 .env 后运行 `sh deploy.sh` 重新创建容器。

## 手机 SSH 转发

在支持本地端口转发的 SSH 客户端中选择 VPS，新建 Local 转发。手机监听地址和远端目标地址均填 `127.0.0.1`，端口均填 `8765`。不要开启允许其他设备访问。保持连接，在手机浏览器访问 <http://127.0.0.1:8765/>。此入口在启用 HTTPS 后仍然可用。

## 更新与数据

通过 Git 部署后运行 `tg-update`。管理员密码可用 `docker compose exec checkin cat /app/private/admin.txt` 查看。管理密码、会话和任务都保存在 state 卷，勿运行 `docker compose down -v`。更多操作见 [维护与排错](README.md#ops)。
