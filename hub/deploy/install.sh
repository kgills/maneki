#!/usr/bin/env bash
# Install or upgrade Neko's systemd services on a Pi.
#
#   sudo hub/deploy/install.sh           # satellite: the listener and watchdog
#   sudo hub/deploy/install.sh --main    # main Neko: also the store, API,
#                                        # alerts and backup
#
# Installs the package into a venv in /opt/neko, the service files, and
# their settings in /etc/default (only if they do not exist yet), then
# enables and (re)starts the services. On the main Neko it also enables the
# nightly backup timer, and installs sqlite3, which the README's database
# and restore steps use; the backup needs rclone and its settings, see
# hub/README.md. Safe to run again to upgrade; a main Neko stays one without
# repeating --main.
set -euo pipefail

services=(neko-listener neko-watchdog)
timers=()
case "${1:-}" in
    --main) main=yes ;;
    "") main=$([ -e /etc/systemd/system/neko-store.service ] && echo yes || echo no) ;;
    *) echo "usage: $0 [--main]" >&2; exit 2 ;;
esac
if [ "$main" = yes ]; then
    services+=(neko-store neko-api neko-alert)
    timers+=(neko-backup)
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "run with sudo" >&2
    exit 1
fi

# For looking at the database and checking a backup (hub/README.md). The
# services do not need it, so a failed install only warns.
if [ "$main" = yes ] && ! command -v sqlite3 >/dev/null; then
    if apt-get install --yes --quiet sqlite3 >/dev/null ||
        { apt-get update --quiet >/dev/null && apt-get install --yes --quiet sqlite3 >/dev/null; }; then
        echo "installed sqlite3"
    else
        echo "warning: sqlite3 not installed; install it with: sudo apt install sqlite3" >&2
    fi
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

for service in "${services[@]}" "${timers[@]}"; do
    install -m 644 "$here/$service.service" /etc/systemd/system/
    if [ ! -e "/etc/default/$service" ]; then
        install -m 644 "$here/$service.default" "/etc/default/$service"
        echo "created /etc/default/$service"
    fi
done
for timer in "${timers[@]}"; do
    install -m 644 "$here/$timer.timer" /etc/systemd/system/
done
# Rollouts asked for through neko-api (hub/README.md).
if [ "$main" = yes ]; then
    install -m 644 "$here/neko-rollout.service" "$here/neko-rollout.path" /etc/systemd/system/
fi

# The store's files need an owner that stays the same.
if [ "$main" = yes ] && ! id neko >/dev/null 2>&1; then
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
for timer in "${timers[@]}"; do
    systemctl enable --quiet --now "$timer.timer"
    systemctl --no-pager list-timers "$timer.timer"
done
if [ "$main" = yes ]; then
    install -d -o neko -g neko -m 750 /var/lib/neko/rollout
    systemctl enable --quiet --now neko-rollout.path
fi
if [ "$main" = yes ]; then
    command -v rclone >/dev/null || echo "note: the backup needs rclone: sudo apt install rclone"
    [ -e /var/lib/neko/rclone.conf ] || echo "note: the backup needs /var/lib/neko/rclone.conf (hub/README.md)"
    grep -q -- '^NEKO_ALERT_ARGS=.*--apns-key-id' /etc/default/neko-alert ||
        echo "note: notifications are only logged until /etc/default/neko-alert has the APNs key (hub/README.md)"
    grep -q -- '^NEKO_API_ARGS=.*--allow-user' /etc/default/neko-api ||
        echo "note: the API refuses every request until /etc/default/neko-api has --allow-user (hub/README.md)"
fi
