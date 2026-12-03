#!/usr/bin/env bash
# Build the Whisker enclosure and check it against the carrier board.
#
#   scripts/build-enclosure.sh [board.step]
#
# Writes STEP, STL and preview images to dist/enclosure/. With no argument
# the board's 3D model is exported from the KiCad project first, which
# needs kicad-cli. Needs the Python packages in
# hardware/enclosure/requirements.txt; a .venv/ in the repository root is
# used if present.
set -euo pipefail

root=$(git rev-parse --show-toplevel)
out=$root/dist/enclosure
python=python3
[[ -x $root/.venv/bin/python ]] && python=$root/.venv/bin/python

mkdir -p "$out"
board=${1:-}
if [[ -z $board ]]; then
    command -v kicad-cli >/dev/null || { echo "error: kicad-cli not found; pass a board STEP file" >&2; exit 1; }
    board=$out/board.step
    kicad-cli pcb export step --force -o "$board" "$root"/hardware/carrier/*.kicad_pcb >/dev/null
fi

"$python" "$root/hardware/enclosure/whisker_enclosure.py" --out "$out" --board "$board" --png
echo "Wrote $out:"
ls -1 "$out"
