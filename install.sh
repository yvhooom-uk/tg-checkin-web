#!/usr/bin/env bash
# Download to a file and run with bash in an interactive terminal.
set +x
set -euo pipefail
fail() { echo "安装中止：$*" >&2; exit 1; }
[[ -t 0 && -t 1 ]] || fail '请直接在 SSH 或本机终端运行，不要用管道或重定向记录密码。'
[[ $(uname -s) == Linux ]] || fail 'Windows、macOS 请按 README 使用本机启动器。'
repo=https://github.com/yvhooom-uk/tg-checkin-web.git
dir="$HOME/tg-checkin-web"
unset TG_DOMAIN COMPOSE_PROFILES COMPOSE_FILE COMPOSE_PROJECT_NAME
echo "Telegram 群签到  ·  安装目录 $dir"
cat <<'MENU'
  1  域名访问（推荐，自动申请 HTTPS 证书）
  2  本机访问（浏览器就在这台 Linux 电脑上）
  3  SSH 转发（无域名的 VPS，手机或电脑访问）
  4  已有 HTTPS 反向代理（宝塔、1Panel、Nginx）
  0  退出
MENU
while true; do
  read -rp '请选择 [1-4，回车选 1]：' mode
  mode=${mode:-1}
  case $mode in
    0) exit 0 ;;
    1) echo '请先将域名解析到本机（Cloudflare 灰云），放行并留空 TCP 80、443。'; break ;;
    2|3) break ;;
    4) echo '需要自行配置证书和反向代理。'; break ;;
    *) echo '请输入 0 到 4。' ;;
  esac
done

dependencies() {
  if command -v git >/dev/null && command -v ss >/dev/null && command -v curl >/dev/null &&
     docker compose version >/dev/null 2>&1; then return; fi
  local ID='' VERSION_CODENAME='' answer pkg
  . /etc/os-release
  [[ $EUID == 0 && ( $ID == debian || $ID == ubuntu ) ]] ||
    fail '请先安装 Git、curl、iproute2、Docker Engine 和 Compose v2，或在 Debian/Ubuntu 上以 root 运行。'
  read -rp '将用 apt 补齐依赖，必要时添加 Docker 官方源并安装 Docker。继续？[Y/n] ' answer
  [[ ${answer:-y} =~ ^[Yy]$ ]] || exit 0
  apt-get update
  apt-get install -y --no-remove ca-certificates git curl iproute2
  if ! command -v docker >/dev/null; then
    if ! apt-cache show docker-ce >/dev/null 2>&1; then
      [[ -n $VERSION_CODENAME && ! -e /etc/apt/sources.list.d/tg-docker.list ]] ||
        fail '请检查系统版本和 Docker 软件源。'
      install -d -m 0755 /etc/apt/keyrings
      local base="https://download.docker.com/linux/$ID"
      local key=/etc/apt/keyrings/tg-docker.asc
      curl -fsSL "$base/gpg" -o "$key"
      chmod 644 "$key"
      echo "deb [arch=$(dpkg --print-architecture) signed-by=$key] $base $VERSION_CODENAME stable" > /etc/apt/sources.list.d/tg-docker.list
      apt-get update
    fi
    apt-get install -y --no-remove docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  elif ! docker compose version >/dev/null 2>&1; then
    for pkg in docker-compose-plugin docker-compose-v2 docker-compose; do
      if apt-cache show "$pkg" 2>/dev/null | grep -E '^Version: ([0-9]+:)?[2-9]\.' >/dev/null; then
        apt-get install -y --no-remove "$pkg"
        break
      fi
    done
  fi
}
echo '正在检查依赖…'
dependencies
docker compose version >/dev/null || fail '缺少 Docker Compose v2，请按 https://docs.docker.com/compose/install/linux/ 安装插件。'
if ! docker info >/dev/null 2>&1; then
  if [[ $EUID == 0 ]] && command -v systemctl >/dev/null; then systemctl start docker || true; fi
  docker info >/dev/null || fail '请检查 Docker 服务与当前用户权限。'
fi
if [[ ! -e $dir ]]; then
  git clone --branch main "$repo" "$dir"
fi
cd "$dir"
[[ -d .git && $(git remote get-url origin) == "$repo" ]] || fail '同名目录已存在，请核对原安装位置。'
[[ -f theme.py && -f domain.sh ]] || fail '请在原目录先执行 tg-update。'
. ./domain.sh
domain=''
if [[ $mode == 1 || $mode == 4 ]]; then
  while true; do
    read -rp '输入域名（如 checkin.example.com，输入 0 退出）：' domain
    [[ $domain != 0 ]] || exit 0
    domain=${domain,,}
    valid_domain "$domain" && break
    echo '只填完整域名，不含 https://、端口或路径。'
  done
fi
if [[ -e .env ]]; then
  saved=$(sed -n 's/^TG_DOMAIN=//p' .env)
  profiles=$(sed -n 's/^COMPOSE_PROFILES=//p' .env)
  expected=''
  if [[ $mode == 1 ]]; then expected=https; fi
  [[ $saved == "$domain" && $profiles == "$expected" ]] ||
    fail '检测到其他部署配置，已保留。更新请用 tg-update，切换方式见 VPS.md。'
fi
if [[ $mode == 4 && ! -e .env ]]; then
  (set -C; printf 'TG_DOMAIN=%s\n' "$domain" > .env)
fi
echo '正在部署，首次下载镜像可能需要几分钟…'
export TG_WIZARD=1
if [[ $mode == 1 ]]; then
  sh enable-https.sh "$domain" || fail "请检查上方提示。项目目录 $dir，排查后重新运行向导。"
else
  sh deploy.sh || fail "请在 $dir 运行 docker compose logs --tail=50 checkin。"
fi
password=$(docker compose exec -T checkin cat /app/private/admin.txt)
[[ -n $password ]] || fail '未能读取密码，请检查容器状态。'
echo
echo '────────  群签到后台已启动  ────────'
case $mode in
  1) echo "访问网址  https://$domain/" ;;
  2) echo '本机网址  http://127.0.0.1:8765/ （仅本机浏览器）' ;;
  3) echo '请在自己的电脑另开终端，替换 SSH 用户名及地址，保持连接：'
     echo 'ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 用户名@服务器地址'
     echo '手机可用 SSH 客户端的本地转发，两端均填 127.0.0.1 和 8765。'
     echo '转发后打开  http://127.0.0.1:8765/' ;;
  4) echo '还需配置 HTTPS 反代至 http://127.0.0.1:8765，保留 Host，设置 X-Forwarded-Proto 为 https。'
     echo "反代完成后打开  https://$domain/ （尚未验证外部访问）" ;;
esac
printf '用户名    admin\n密码      %s\n' "$password"
unset password
echo '请保存密码，勿分享终端截图。网页内再连接自己的 Telegram 账号。'
echo "项目目录  $dir"
if [[ $(command -v tg-update || true) == "$dir/tg-update" || $(readlink "$(command -v tg-update || true)" || true) == "$dir/tg-update" ]]; then
  echo '后续更新  tg-update'
else
  echo "后续更新  $dir/tg-update"
fi
