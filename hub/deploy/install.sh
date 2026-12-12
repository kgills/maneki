#!/usr/bin/env bash
# Install or upgrade the Neko listener as a systemd service on a Pi.
#
#   sudo hub/deploy/install.sh
#
# Installs the package into a venv in /opt/neko, the service file, and
# /etc/default/neko-listener (only if it does not exist yet), then enables
# and (re)starts the service. Safe to run again to upgrade.
set -euo pipefail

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

install -m 644 "$here/neko-listener.service" /etc/systemd/system/
if [ ! -e /etc/default/neko-listener ]; then
    install -m 644 "$here/neko-listener.default" /etc/default/neko-listener
    echo "created /etc/default/neko-listener"
fi

systemctl daemon-reload
systemctl enable --quiet neko-listener.service
systemctl restart neko-listener.service
systemctl --no-pager --lines=0 status neko-listener.service || true
