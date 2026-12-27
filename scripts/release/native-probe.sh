#!/usr/bin/env bash
# Exercise the packaged entrypoint and its own health scheduler on native Linux.
set -euo pipefail

image=${1:?image reference required}
version=${2:?expected version required}
commit=${3:?expected commit required}
arch=${4:?expected architecture required}
case "$arch" in
  amd64) native=x86_64 ;;
  arm64) native=aarch64 ;;
  *) exit 2 ;;
esac
host="$(uname -s)/$(uname -m)"
engine="$(docker info --format '{{.OSType}}/{{.Architecture}}')"
[[ "$host" == "Linux/$native" ]]
[[ "$engine" == "linux/$native" || "$engine" == "linux/$arch" ]]
docker image inspect "$image" | jq -e --arg arch "$arch" '
  .[0] | .Os == "linux" and .Architecture == $arch and
  .Config.Entrypoint == ["/app/owlmail"] and .Config.User == "owlmail" and
  .Config.Healthcheck.Test == ["CMD-SHELL", "/app/owlmail healthcheck --container"] and
  .Config.Healthcheck.Interval == 30000000000 and .Config.Healthcheck.Timeout == 3000000000 and
  .Config.Healthcheck.StartPeriod == 5000000000 and .Config.Healthcheck.Retries == 3
'
container="$(docker run --detach --network none --pull never "$image")"
trap 'docker rm --force "$container" >/dev/null' EXIT
for _ in {1..90}; do
  state="$(docker inspect --format '{{.State.Health.Status}}' "$container")"
  [[ "$state" == healthy ]] && break
  [[ "$state" == starting ]]
  sleep 1
done
[[ "$state" == healthy ]]
pid1="$(docker exec "$container" sh -c 'tr "\000" "\n" </proc/1/cmdline | head -n1')"
[[ "$pid1" == /app/owlmail ]]
docker exec "$container" /app/owlmail healthcheck --container
docker exec "$container" /app/owlmail healthcheck --container --ready
docker exec "$container" wget -qO- http://127.0.0.1:1080/api/v1/version |
  jq -e --arg version "$version" --arg commit "$commit" --arg arch "$arch" '
    .version == $version and .commit == $commit and .platform == ("linux/" + $arch)
  '
docker exec "$container" sha256sum /app/owlmail
printf 'PASS host=%s engine=%s image=%s health=%s pid1=%s version=%s commit=%s\n' \
  "$host" "$engine" "$image" "$state" "$pid1" "$version" "$commit"
