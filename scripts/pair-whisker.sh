#!/usr/bin/env bash
# Pair a Whisker plugged into this computer by USB with Neko, using
# out-of-band data (docs/downlink.md, Pairing). Run it on a computer that
# can reach Neko over SSH, with sudo allowed there:
#
#   scripts/pair-whisker.sh /dev/ttyACM0 neko-0.local
#   scripts/pair-whisker.sh /dev/cu.usbmodem14201 neko-0.local --every 1   # lamp
#
# Options after the host go to neko-update on Neko (hub/README.md). The node
# must stay plugged in until it is paired: it refuses pairing without USB.
set -euo pipefail

if [ $# -lt 2 ]; then
	echo "usage: $0 <serial port> <ssh host of Neko> [neko-update options]" >&2
	exit 2
fi
port=$1
host=$2
shift 2
# The installed command; set NEKO_UPDATE to try another install.
command=${NEKO_UPDATE:-/opt/neko/venv/bin/neko-update}

if [ "$(uname)" = Darwin ]; then
	stty -f "$port" 115200 raw -echo
else
	stty -F "$port" 115200 raw -echo
fi
exec 3<>"$port"
printf 'oob\r\n' >&3
line=""
while IFS= read -r -t 5 line <&3; do
	line=${line%$'\r'}
	case "$line" in
	oob\ * | error\ *) break ;;
	esac
done
exec 3>&-
case "$line" in
oob\ *) ;;
*)
	echo "no out-of-band data from $port: ${line:-no answer}" >&2
	exit 1
	;;
esac
echo "out-of-band data read; Neko pairs in the node's next slot (up to 5 min)"

# The data goes over SSH on stdin only, never on a command line, where
# other users of either computer could read it.
printf '%s\n' "$line" | ssh "$host" sudo "$command" "$@" pair
