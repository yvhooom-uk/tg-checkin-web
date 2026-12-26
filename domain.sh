# Shared by deploy.sh and enable-https.sh. Never source .env as shell code.
valid_domain() {
  [ "${#1}" -le 253 ] &&
    ! printf %s "$1" | grep -q '[^a-z0-9.-]' &&
    [ "$(printf %s "$1" | wc -l)" -eq 0 ] &&
    printf '%s\n' "$1" | grep -Eq '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$'
}

save_domain() {
  valid_domain "$1" || { echo '请填写完整域名，例如 checkin.example.com，不含协议、端口或路径。' >&2; return 1; }
  tmp=$(mktemp .env.XXXXXX)
  if [ -f .env ]; then
    sed '/^TG_DOMAIN=/d; /^COMPOSE_PROFILES=/d' .env > "$tmp"
  fi
  printf '\nTG_DOMAIN=%s\nCOMPOSE_PROFILES=https\n' "$1" >> "$tmp"
  mv "$tmp" .env
}
