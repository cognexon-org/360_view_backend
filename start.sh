#!/usr/bin/env bash
# Runs the studio, the backend and the file store together on one address.
#
#   bash start.sh          start, for this computer and your Wi-Fi
#   bash start.sh share    the same, plus a free public https link while it runs
#   bash start.sh stop     stop everything; your projects are kept
set -uo pipefail
cd "$(dirname "$0")" || exit 1
action="${1:-start}"
say() { printf '%s\n' "$*"; }
fail() { printf '\n%s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "Docker is not installed. Install Docker Desktop from https://www.docker.com/products/docker-desktop and run this again."
docker info >/dev/null 2>&1 || fail "Docker is not running. Open Docker Desktop, wait until it says it is running, and run this again."
docker compose version >/dev/null 2>&1 || fail "This Docker is too old. Update Docker Desktop and run this again."

needed=4000001  # Studio 4.0.1: the first one that can share this address
# 4.0.1 becomes 4000001. A folder that is not the studio becomes 0.
studio_version() {
  local text a b c
  grep -qs '"propertytour360-designer-studio"' "$1/package.json" || { echo 0; return; }
  text="$(sed -n 's/.*"version": *"\([0-9][0-9.]*\).*/\1/p' "$1/package.json" | head -1)"
  IFS=. read -r a b c _ <<< "$text"
  echo $(( 10#${a:-0} * 1000000 + 10#${b:-0} * 1000 + 10#${c:-0} ))
}
# Older copies often sit in the same place, so take the newest. The nearest wins when two are the same.
find_studio() {
  local folder version best=0 newest=''
  for folder in ../Designer_Studio* ../Designer_Studio*/Designer_Studio* ../../Designer_Studio* ../../Designer_Studio*/Designer_Studio*; do
    version="$(studio_version "$folder")"
    if [ "$version" -gt "$best" ]; then best="$version"; newest="$folder"; fi
  done
  if [ -n "$newest" ]; then (cd "$newest" && pwd); fi
}
secret() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }

make_env() {
  [ -f .env ] && return
  sed -e "s/^JWT_SECRET=.*/JWT_SECRET=$(secret)/" -e "s/^OTP_SECRET=.*/OTP_SECRET=$(secret)/" \
      -e "s/^VISION_SHARED_SECRET=.*/VISION_SHARED_SECRET=$(secret)/" -e "s/^MINIO_ROOT_PASSWORD=.*/MINIO_ROOT_PASSWORD=$(secret)/" .env.example > .env
  say "Made .env with new passwords."
}
setting() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1; }
lan_address() {
  if command -v ip >/dev/null 2>&1; then ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1
  elif command -v ipconfig >/dev/null 2>&1; then local card; for card in en0 en1 en2 en3; do ipconfig getifaddr "$card" 2>/dev/null && break; done
  fi
}

make_env
if [ -z "${STUDIO_FOLDER:-}" ]; then
  STUDIO_FOLDER="$(find_studio)"
  if [ "$action" != stop ]; then
    [ -n "$STUDIO_FOLDER" ] || fail "The studio folder was not found. Unzip Designer_Studio next to this folder and run this again."
    [ "$(studio_version "$STUDIO_FOLDER")" -ge "$needed" ] || fail "Only an older studio was found, in $STUDIO_FOLDER. This needs studio 4.0.1 or newer. Unzip the new one next to this folder and run this again."
  fi
fi
export STUDIO_FOLDER="${STUDIO_FOLDER:-.}"  # stopping works without it
if [ "$action" != stop ]; then
  [ -f "$STUDIO_FOLDER/package.json" ] || fail "There is no studio in $STUDIO_FOLDER. Correct STUDIO_FOLDER, or leave it out to let this file find the studio."
  say "Studio folder: $STUDIO_FOLDER"
fi
port="${PT360_PORT:-$(setting PT360_PORT)}"; port="${port:-8088}"; export PT360_PORT="$port"
files=(-f docker-compose.yml -f docker-compose.all.yml)
[ "${PT360_GPU:-$(setting PT360_GPU)}" = 1 ] && files+=(-f docker-compose.gpu.yml)
compose() { docker compose "${files[@]}" "$@"; }

case "$action" in
  stop) compose --profile share down && say "Stopped. Your projects are kept for next time."; exit ;;
  start) profile=() ;;
  share) profile=(--profile share) ;;
  *) fail "Use: bash start.sh, bash start.sh share, or bash start.sh stop" ;;
esac

# A public link from an earlier "share" must not stay open unnoticed.
[ "$action" = share ] || compose --profile share rm -sf tunnel >/dev/null 2>&1
say "Starting. The first time downloads about 2 GB, so it can take a while."
compose ${profile[@]+"${profile[@]}"} up -d --build || fail "Something did not start. The lines above say what. If the port is in use, put PT360_PORT=8090 in the .env file and run this again."

ready=''
for _ in $(seq 1 90); do
  if curl -fsS -m 5 "http://localhost:$port/health" >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
[ -n "$ready" ] || fail "It started, but does not answer yet. See why with: docker compose -p pt360 logs api vision gateway"

say ""
say "Ready."
say "  On this computer:  http://localhost:$port"
if [ -n "${CODESPACE_NAME:-}" ]; then
  say "  In your browser:   https://$CODESPACE_NAME-$port.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
else
  lan="$(lan_address)"
  if [ -n "$lan" ]; then
    say "  On the same Wi-Fi: http://$lan:$port"
    say "  In the phone app:  type $lan:$port as the server address"
  fi
fi
[ "$(setting DEV_OTP_EXPOSE)" = true ] && say "Sign in with any mobile number. This is a test set-up, so the code appears on the screen."

if [ "$action" = share ]; then
  link=''
  for _ in $(seq 1 45); do
    link="$(compose --profile share logs --no-color tunnel 2>/dev/null | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -1)"
    [ -n "$link" ] && break
    sleep 2
  done
  say ""
  if [ -n "$link" ]; then
    say "  Public link:       $link"
    say "It works while this computer is on, and changes each time you share."
    say "Anyone with the link can sign in, because the code appears on the screen. Use it with sample data only."
  else
    say "The public link did not come up. The tunnel says:"
    compose --profile share logs --no-color --tail 5 tunnel
  fi
elif [ -z "${CODESPACE_NAME:-}" ]; then
  if [ "$(uname)" = Darwin ]; then open "http://localhost:$port"
  elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then xdg-open "http://localhost:$port" >/dev/null 2>&1; fi
fi
exit 0
