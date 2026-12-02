#!/usr/bin/env bash
# Export fabrication outputs for a KiCad project under hardware/.
#
#   scripts/release-hw.sh <project> <version>
#   scripts/release-hw.sh carrier v1.0
#
# Runs ERC and DRC, then writes gerbers, drill files, placement, BOM,
# schematic PDF and a STEP model to hardware/fab/<project>-<version>/.
# It does not commit, tag or publish; see docs/releasing.md.
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "usage: $0 <project> <version>   e.g. $0 carrier v1.0" >&2
    exit 2
fi
project=$1
version=$2

if [[ ! $version =~ ^v[0-9]+\.[0-9]+$ ]]; then
    echo "error: version must look like v1.0" >&2
    exit 2
fi
command -v kicad-cli >/dev/null || { echo "error: kicad-cli not found" >&2; exit 1; }

root=$(git rev-parse --show-toplevel)
src=$root/hardware/$project
out=$root/hardware/fab/$project-$version
name=whisker-$project-$version

shopt -s nullglob
pcbs=("$src"/*.kicad_pcb)
shopt -u nullglob
if [[ ${#pcbs[@]} -ne 1 ]]; then
    echo "error: expected exactly one .kicad_pcb in $src" >&2
    exit 1
fi
pcb=${pcbs[0]}
sch=${pcb%.kicad_pcb}.kicad_sch
[[ -f $sch ]] || { echo "error: missing $sch" >&2; exit 1; }

if [[ -n $(git -C "$root" status --porcelain -- "$src") ]]; then
    echo "error: uncommitted changes in hardware/$project; commit them first" >&2
    exit 1
fi
if [[ -e $out ]]; then
    echo "error: $out already exists; released revisions are never regenerated" >&2
    exit 1
fi

mkdir -p "$out/gerbers"
trap 'echo "export failed; removing $out" >&2; rm -rf "$out"' ERR

kicad-cli sch erc --exit-code-violations -o "$out/erc.rpt" "$sch"
kicad-cli pcb drc --exit-code-violations -o "$out/drc.rpt" "$pcb"

kicad-cli pcb export gerbers -o "$out/gerbers/" "$pcb"
kicad-cli pcb export drill   -o "$out/gerbers/" "$pcb"
(cd "$out/gerbers" && zip -q -r "../$name-gerbers.zip" .)
rm -r "$out/gerbers"

kicad-cli pcb export pos --format csv --units mm -o "$out/$name-pos.csv" "$pcb"
kicad-cli sch export bom -o "$out/$name-bom.csv" "$sch"
kicad-cli sch export pdf -o "$out/$name-schematic.pdf" "$sch"
kicad-cli pcb export step -o "$out/$name.step" "$pcb"

git -C "$root" rev-parse HEAD > "$out/SOURCE_COMMIT"

echo "Wrote $out:"
ls -1 "$out"
