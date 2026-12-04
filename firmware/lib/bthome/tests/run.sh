#!/usr/bin/env bash
# Build and run the BTHome encoder tests on this machine.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

${CC:-cc} -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -g \
    -o "$out/test_bthome" "$here/test_bthome.c" "$here/../bthome.c"
"$out/test_bthome"
