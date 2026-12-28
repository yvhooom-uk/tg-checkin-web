#!/bin/sh
set -eu
cd "$(dirname "$0")"

install_update() {
  [ -d .git ] || [ -f .git ] || return 0
  bin="$HOME/.local/bin"
  if [ "$(id -u)" = 0 ]; then bin=/usr/local/bin; fi
  mkdir -p "$bin" || return 1
  target="$(pwd -P)/tg-update"
  if [ "$(readlink "$bin/tg-update" || true)" != "$target" ]; then
    ln -sT "$target" "$bin/tg-update" || return 1
  fi
  echo '后续更新请运行 tg-update'
  case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "请将 $bin 加入 PATH" ;;
  esac
}

docker compose version >/dev/null
# The original installer wrote only COMPOSE_PROFILES=https.
. ./domain.sh
if [ -f .env ] && [ "$(cat .env)" = 'COMPOSE_PROFILES=https' ] && [ -z "${TG_DOMAIN:-}" ]; then
  legacy=$(git show 'HEAD@{1}:Caddyfile' 2>/dev/null | awk '$2 == "{" && $1 ~ /^[a-zA-Z0-9.-]+$/ {print $1; exit}')
  if ! valid_domain "$legacy" || ! docker compose --profile https ps --services --all | grep -qx caddy; then
    echo '未检测到旧版域名，请执行 sh enable-https.sh 重新指定。'
    exit 1
  fi
  save_domain "$legacy"
  echo '已保留原域名'
fi
configured=$(docker compose config --format json | sed -n 's/.*"TG_DOMAIN": *"\([^"]*\)".*/\1/p' | head -1)
if [ -n "$configured" ] || docker compose config --services | grep -qx caddy; then
  valid_domain "$configured" || { echo '请检查 .env 中的 TG_DOMAIN。'; exit 1; }
fi
docker compose config -q
docker compose up -d --build
for attempt in $(seq 1 30); do
  if docker compose exec -T checkin python -c '
import base64, pathlib, urllib.request
password = pathlib.Path("/app/private/admin.txt").read_text().strip()
token = base64.b64encode(("admin:"+password).encode()).decode()
req = urllib.request.Request("http://127.0.0.1:8765/", headers={"Authorization":"Basic "+token})
with urllib.request.urlopen(req,timeout=2) as r:
    assert r.status == 200 and b"Telegram" in r.read()
' 2>/dev/null; then
    if [ "${TG_WIZARD:-}" = 1 ]; then
      install_update >/dev/null || echo '请使用项目目录内的 tg-update 更新。' >&2
      exit 0
    fi
    echo '后台已响应。通过 SSH 转发访问 http://127.0.0.1:8765/ ，用户名 admin。'
    if [ -n "$configured" ]; then echo "域名入口 https://$configured/"; fi
    echo '查看密码请运行 docker compose exec checkin cat /app/private/admin.txt'
    install_update || echo "部署成功，但无法安装 tg-update，请检查目录权限或同名文件。" >&2
    exit 0
  fi
  sleep 1
done
echo '后台未就绪，请运行 docker compose logs --tail=50 checkin' >&2
exit 1
