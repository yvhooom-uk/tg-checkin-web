#!/bin/sh
set -eu
cd "$(dirname "$0")"
. ./domain.sh
domain=${1:-}
if [ -z "$domain" ]; then
  printf '请输入你的域名（如 checkin.example.com）：'
  read -r domain
fi
domain=$(printf %s "$domain" | tr 'A-Z' 'a-z')
valid_domain "$domain" || { echo '域名格式错误，请勿包含协议、端口或路径。'; exit 1; }
if [ -f .env ] && grep '^COMPOSE_PROFILES=' .env | grep -qv '^COMPOSE_PROFILES=https$'; then
  echo '已有其他 Compose 配置，请手动合并。'
  exit 1
fi
if docker compose --profile https ps --status running --services | grep -qx caddy; then
  echo 'Caddy 已运行'
else
  listeners=$(ss -H -lnt '( sport = :80 or sport = :443 )')
  if [ -n "$listeners" ]; then
    echo "80 或 443 已被占用，未启动 Caddy。请检查现有服务。"
    exit 1
  fi
fi
save_domain "$domain"
sh deploy.sh
echo '等待 HTTPS 证书及后台认证响应…'
for i in $(seq 1 30); do
  if [ "$(curl --noproxy '*' --resolve "$domain:443:127.0.0.1" -s --max-time 3 -o /dev/null -w '%{http_code}' "https://$domain/")" = 401 ]; then
    echo "HTTPS 已就绪 https://$domain/"
    exit 0
  fi
  sleep 2
done
echo '尚未验证 HTTPS，请检查 DNS、防火墙及 docker compose logs --tail=40 caddy'
exit 1
