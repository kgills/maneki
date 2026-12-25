#!/usr/bin/env bash
# Check commit subjects (and optionally a pull request title) against the
# Conventional Commits convention in docs/releasing.md.
#
#   scripts/check-commit-format.sh <git-range>
#   scripts/check-commit-format.sh origin/develop..HEAD
#
# If PR_TITLE is set in the environment, it is checked too. Merge commits
# are skipped. The " (#N)" that GitHub adds to a squash-merged pull
# request's title is not counted: the title was checked without it.
set -euo pipefail

types='feat|fix|docs|ci|build|refactor|test|chore'
scopes='fw|hw|hub|app'
pattern="^(($types)(\(($scopes)\))?!?|release): [^ ].*$"
max_len=72

fail=0
check() {
    local kind=$1 text=$2
    local counted=$text
    if [[ $kind == commit && $text =~ ^(.*)\ \(#[0-9]+\)$ ]]; then
        counted=${BASH_REMATCH[1]}
    fi
    if [[ ! $text =~ $pattern ]]; then
        echo "FAIL $kind: $text"
        echo "     expected: type(scope): summary"
        fail=1
    elif (( ${#counted} > max_len )); then
        echo "FAIL $kind: $text"
        echo "     ${#counted} characters; the limit is $max_len"
        fail=1
    else
        echo "ok   $kind: $text"
    fi
}

if [[ $# -ne 1 ]]; then
    echo "usage: $0 <git-range>" >&2
    exit 2
fi

if [[ -n ${PR_TITLE:-} ]]; then
    check "title " "$PR_TITLE"
fi

while IFS= read -r subject; do
    check "commit" "$subject"
done < <(git log --no-merges --format=%s "$1")

if (( fail )); then
    echo
    echo "Types: ${types//|/, } (or release). Scopes: ${scopes//|/, } (optional)."
    echo "See docs/releasing.md."
    exit 1
fi
