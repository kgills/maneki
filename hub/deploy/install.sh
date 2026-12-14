#!/usr/bin/env bash
# Install or upgrade Neko's systemd services on a Pi.
#
#   sudo hub/deploy/install.sh           # satellite: the listener only
#   sudo hub/deploy/install.sh --main    # main Neko: the listener and the store
#
# Installs the package into a venv in /opt/neko, the service files, and
# their settings in /etc/default (only if they do not exist yet), then
# enables and (re)starts the services. Safe to run again to upgrade; a main
# Neko stays one without repeating --main.
set -euo pipefail

services=(neko-listener)
case "${1:-}" in
    --main) services+=(neko-store) ;;
    "") if [ -e /etc/systemd/system/neko-store.service ]; then services+=(neko-store); fi ;;
    *) echo "usage: $0 [--main]" >&2; exit 2 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    echo "run with sudo" >&2
    exit 1
fi

here=$(cd "$(dirname "$0")" && pwd)
hub=$(dirname "$here")
prefix=/opt/neko

# Build from a copy, so no root-owned build files land in the source tree.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$hub" "$work/hub"
rm -rf "$work/hub"/{.venv,build,src/*.egg-info}

python3 -m venv "$prefix/venv"
# Same version number on every development install, so remove first.
"$prefix/venv/bin/pip" uninstall --quiet --yes neko 2>/dev/null || true
"$prefix/venv/bin/pip" install --quiet "$work/hub"
echo "installed: neko $("$prefix/venv/bin/neko-listen" --version)"

for service in "${services[@]}"; do
    install -m 644 "$here/$service.service" /etc/systemd/system/
    if [ ! -e "/etc/default/$service" ]; then
        install -m 644 "$here/$service.default" "/etc/default/$service"
        echo "created /etc/default/$service"
    fi
done

# The store's files need an owner that stays the same.
if [[ " ${services[*]} " == *" neko-store "* ]] && ! id neko >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin neko
    echo "created the system user neko"
fi

systemctl daemon-reload
for service in "${services[@]}"; do
    systemctl enable --quiet "$service.service"
    systemctl restart "$service.service"
    systemctl --no-pager --lines=0 status "$service.service" || true
done
