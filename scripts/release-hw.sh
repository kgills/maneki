#!/usr/bin/env bash
# Check a KiCad project under hardware/ and export its fabrication outputs.
#
#   scripts/release-hw.sh <project> [version]
#   scripts/release-hw.sh carrier
#   scripts/release-hw.sh carrier v1.0
#
# The version is the revision in the KiCad title block (for example v1.0).
# The schematic and board must agree, and if a version is given on the
# command line it must match too.
#
# Runs ERC and DRC, then writes gerbers, drill files, placement, BOM,
# schematic PDF and a STEP model to dist/hw-<project>-<version>/.
# It does not tag or publish; see docs/releasing.md.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo "usage: $0 <project> [version]   e.g. $0 carrier v1.0" >&2
    exit 2
fi
project=$1
command -v kicad-cli >/dev/null || { echo "error: kicad-cli not found" >&2; exit 1; }

root=$(git rev-parse --show-toplevel)
src=$root/hardware/$project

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

# Revision from the title block of each file.
revision() { sed -n 's/^[[:space:]]*(rev "\(.*\)")[[:space:]]*$/\1/p' "$1" | head -n 1; }
pcb_rev=$(revision "$pcb")
sch_rev=$(revision "$sch")
if [[ -z $pcb_rev || -z $sch_rev ]]; then
    echo "error: no revision in the title block (board: '$pcb_rev', schematic: '$sch_rev')" >&2
    exit 1
fi
if [[ $pcb_rev != "$sch_rev" ]]; then
    echo "error: board revision '$pcb_rev' and schematic revision '$sch_rev' differ" >&2
    exit 1
fi
version=${2:-$pcb_rev}
if [[ $version != "$pcb_rev" ]]; then
    echo "error: requested version '$version' but the title block says '$pcb_rev'" >&2
    exit 1
fi
if [[ ! $version =~ ^v[0-9]+\.[0-9]+$ ]]; then
    echo "error: revision '$version' must look like v1.0" >&2
    exit 1
fi

if [[ -n $(git -C "$root" status --porcelain -- "$src") ]]; then
    echo "error: uncommitted changes in hardware/$project; commit them first" >&2
    exit 1
fi

out=$root/dist/hw-$project-$version
name=whisker-$project-$version
rm -rf "$out"
mkdir -p "$out/gerbers"
trap 'echo "export failed; see reports in $out" >&2' ERR

echo "== $project $version"
kicad-cli sch erc --severity-all --exit-code-violations -o "$out/erc.rpt" "$sch"
kicad-cli pcb drc --severity-all --schematic-parity --exit-code-violations \
    -o "$out/drc.rpt" "$pcb"

kicad-cli pcb export gerbers -o "$out/gerbers/" "$pcb"
kicad-cli pcb export drill   -o "$out/gerbers/" "$pcb"
(cd "$out/gerbers" && zip -q -r "../$name-gerbers.zip" .)
rm -r "$out/gerbers"

kicad-cli pcb export pos --format csv --units mm -o "$out/$name-pos.csv" "$pcb"
kicad-cli sch export bom -o "$out/$name-bom.csv" "$sch"
kicad-cli sch export pdf -o "$out/$name-schematic.pdf" "$sch"
kicad-cli pcb export step --force -o "$out/$name.step" "$pcb"

git -C "$root" rev-parse HEAD > "$out/SOURCE_COMMIT"

# KiCad rewrites project files when it runs; a release must not depend on that.
if [[ -n $(git -C "$root" status --porcelain -- "$src") ]]; then
    echo "error: KiCad modified files in hardware/$project during export:" >&2
    git -C "$root" status --short -- "$src" >&2
    exit 1
fi

echo "Wrote $out:"
ls -1 "$out"
