#!/usr/bin/env bash
# Build and run the transmit power policy tests on this machine.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

${CC:-cc} -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -g \
    -o "$out/test_power_policy" "$here/test_power_policy.c" "$here/../power_policy.c"
"$out/test_power_policy"
