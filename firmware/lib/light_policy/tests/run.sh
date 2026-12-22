#!/usr/bin/env bash
# Build and run the lamp policy tests on this machine.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

${CC:-cc} -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -g \
    -o "$out/test_light_policy" "$here/test_light_policy.c" "$here/../light_policy.c"
"$out/test_light_policy"
