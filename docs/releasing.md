# Release procedure

Firmware, hardware and hub release independently. A release is made by
bumping that part's version on `develop` and merging `develop` into `main`.

## Branches

| Branch | Purpose | Rules |
|---|---|---|
| `develop` | All work lands here. Default branch. | Changes arrive only as pull requests, squash-merged. No direct pushes. CI checks every pull request; nothing is published. |
| `main` | Released states only. | Changes arrive only as pull requests from `develop`, merged with a merge commit (not squash or rebase). No direct pushes. |

`main` means "everything released so far"; the per-part tags are the
version markers.

### Working on `develop`

- Every change goes on a short-lived branch and reaches `develop` through
  a pull request.
- Pull requests into `develop` are squash-merged, so each one becomes a
  single commit on `develop` whose subject is the pull request title.
- Do not stack one branch on another that is still open: after the first
  is squash-merged, the second no longer shares its history and conflicts.
- `develop` is merged into `main` with a merge commit, never squashed, so
  the two branches keep a shared history.

Both rules are enforced by repository rulesets on GitHub.

### Commit messages and pull request titles

Both use the Conventional Commits format: `type(scope): summary`.

| Type | Use for |
|---|---|
| `feat` | New capability |
| `fix` | Bug fix |
| `docs` | Documentation only |
| `ci` | Workflows and CI configuration |
| `build` | Build system, SDK version, dependencies |
| `refactor` | Restructuring with no behaviour change |
| `test` | Tests only |
| `chore` | Anything else that does not affect a released part |

Scopes name the part: `fw`, `hw`, `hub`, `app` (the iPhone app). Omit the scope for changes that
are not specific to one part, such as `docs:` or `ci:`.

A breaking change adds `!` after the scope, for example
`feat(fw)!: change advertisement format`, and for firmware or hub means a
major version bump.

Examples: `feat(fw): add leak wake input`, `fix(hw): widen battery
connector pads`, `build(fw): update nRF Connect SDK to v3.5.0`.

Release pull requests from `develop` to `main` are titled
`release: fw vX.Y.Z` (listing each part being released).

## Versions and tags

| Part | Tag | Version lives in | Artifacts |
|---|---|---|---|
| Whisker firmware | `fw-vX.Y.Z` | `firmware/app/VERSION` | GitHub Release |
| Hardware (per KiCad project) | `hw-<project>-vX.Y` | PCB silkscreen and KiCad title block revision | GitHub Release |
| Neko hub | `hub-vX.Y.Z` | hub package metadata | GitHub Release |
| iPhone app | none | `MARKETING_VERSION` in `app/project.yml` | TestFlight build |

Tags are created on `main` by the release step, never by hand on `develop`.
Built artifacts are attached to GitHub Releases and are not committed.

### Version rules

**Firmware and hub** (`X.Y.Z`, semantic versioning)
- `X`: the advertisement format in `docs/protocol.md` changes incompatibly.
- `Y`: new feature or sensor; older counterparts still work.
- `Z`: fixes only.
- The firmware reports its version over the air so Neko knows what each
  node runs.

**Hardware** (`X.Y`)
- `X`: pinout or connector change. Needs a new board definition in
  `firmware/boards/`.
- `Y`: same pinout (layout fix, silkscreen, footprint tweak). Existing
  firmware runs unchanged.
- A released revision is never changed; fixes get a new version.

Every firmware changelog entry lists the hardware revisions it supports.

## What happens on a merge to `main`

For each part, the release step compares its version with the existing tags:

- **Version has no tag yet**: build that part, create the tag, and upload
  the artifacts to a GitHub Release marked as a pre-release.
- **Version unchanged and files unchanged**: nothing happens.
- **Files changed but version unchanged**: the merge is rejected. `main`
  must always match what the latest tag describes.

Publishing is not deploying. Nothing is installed on a Whisker, and no
boards are ordered, by this step.

For firmware this is automated (Firmware release, below). Hardware and
hub releases are not yet; do those by hand after the merge:

```
git checkout main && git pull
git tag -a fw-vX.Y.Z -m "Whisker firmware X.Y.Z"      # or hw-carrier-vX.Y
git push origin fw-vX.Y.Z
gh release create fw-vX.Y.Z --prerelease --title "Whisker firmware X.Y.Z" \
    --notes-file <notes> dist/fw-vX.Y.Z/*
```

## Firmware release

On `develop`:
1. Set the new version in `firmware/app/VERSION`.
2. Move the "Unreleased" notes in `firmware/CHANGELOG.md` under a heading
   for the new version, with the supported hardware revisions.
3. Commit and push; confirm CI is green.

Release:
4. Open a pull request from `develop` to `main` and merge it. The firmware
   is built and published as a pre-release (below).

Promote, on one Neko and its test nodes (`neko-update rollout`,
`hub/README.md`). Test nodes are marked `test = true` in Neko's node list:
at least one of each variant in use, running the previous release, with
their USB port within reach so that a bad image can be replaced over USB.

5. On Neko, `sudo /opt/neko/venv/bin/neko-update rollout --dry-run`, then
   without `--dry-run`. A pre-release goes to the test nodes only; each
   must come back running the new image, confirmed.
6. Leave them a day. Their reports keep arriving every minute, the values
   are plausible, and `neko-update info <address>` still reaches each one:
   a release that breaks the slot could not be replaced over Bluetooth.
7. Flash one test node over USB with the new `.uf2` and check: boots,
   advertises, reports, sleep current matches `docs/power.md`. Then flash
   it with the previous release's `.uf2`, to show it can be recovered, and
   roll the pre-release out to it again.
8. If all pass, clear the pre-release flag:
   `gh release edit fw-vX.Y.Z --prerelease=false`. Only releases without
   that flag go to nodes in use. If any fails, leave it as a pre-release
   and fix forward with a new version.
9. On Neko, `sudo /opt/neko/venv/bin/neko-update rollout`: every listed
   node, test nodes first (they already run it, so they are skipped). It
   stops at the first node that fails; that node keeps its old image if
   the new one did not confirm itself. Find out why before rolling out
   again.

**Signing**: CI signs every firmware build with the Whisker key, an ECDSA
P-256 key held as the repository secret `MCUBOOT_SIGNING_KEY`. Its public
half is `firmware/keys/whisker-signing.pub`; MCUboot is built with it and
accepts only images signed with that key. CI stops if the secret does not
match the public key, and verifies each image it built against it.

- Builds without the secret (local builds, and pull requests from forks)
  use MCUboot's public sample key, and CI warns about it. Anyone can sign
  an image such a node accepts, so only CI builds signed with the Whisker
  key go on nodes in use.
- Anyone who can run workflows in this repository can have images signed.
- Keep an offline backup of the private key. If it is lost, nodes can
  still be updated over USB, but no longer wirelessly. If it leaks, make a
  new key, replace the public key and the secret, and reflash every node
  over USB.

Tested on 2026-12-20 on one module, flashed over USB with a CI build signed
this way, and then sent images over the connection slot (`downlink.md`):
an image signed with the sample key was received, refused by MCUboot at the
restart and erased, and the old image kept running; an image signed with
the Whisker key was accepted, started and confirmed itself.

### Firmware release workflow

`.github/workflows/release-fw.yml` runs on every push to `main`:

- If `firmware/app/VERSION` has a version with no `fw-vX.Y.Z` tag yet, it
  builds every variant with the Whisker key (through `firmware.yml`),
  tags the merge commit and publishes a GitHub pre-release. The notes are
  the changelog section headed `## fw-vX.Y.Z (date)`; the run stops
  before building if there is none.
- If the version is tagged and nothing under `firmware/` changed since,
  it does nothing.
- If the version is tagged but `firmware/` changed, it fails: bump the
  version on `develop`.

Run by hand on another branch (Actions, Firmware release, Run workflow),
or on a pull request that changes the workflow or `release_files.py`, it
builds the same files as the artifact `whisker-release` and publishes
nothing.

Each release carries, for each variant (`firmware/scripts/release_files.py`):

| File | Use |
|---|---|
| `whisker-fw-vX.Y.Z-<variant>.uf2` | Flash over USB (MCUboot and the application) |
| `whisker-fw-vX.Y.Z-<variant>.bin` | The signed image, to send over Bluetooth (`neko-update send`) |
| `whisker-fw-vX.Y.Z-<variant>.elf` | Symbols, for debugging that version |

| Variant | Build | Updates over Bluetooth |
|---|---|---|
| `plain` | The default: no connection slot | No, USB only |
| `slot` | `slot.conf`: slot in every fourth report, pairing | Yes, from the paired Neko |
| `lamp` | `light.conf;slot.conf` and `light.overlay` | Yes, slot in every report |

Never send one variant's image to a node running another: a lamp given
`slot` loses its lamp, and a node given `plain` can no longer be updated
over Bluetooth.

`manifest.json` lists the variants for Neko: for each, its files, the
image's size, its SHA-256 (as MCUmgr reports it for the image on a node,
so Neko can tell whether a node already runs it) and `slot_every`, every
how many reports the variant has a slot (`null` without one).
`SOURCE_COMMIT` holds the commit built.

## Hardware release

Release before ordering boards, so every physical board traces to a tag.

On `develop`:
1. Set the version in the silkscreen and the KiCad title block revision.
2. Update `hardware/CHANGELOG.md` and `docs/pinout.md`.
3. Commit and push; confirm the ERC and DRC checks are green.

Release:
4. Open a pull request from `develop` to `main` and merge it. The
   fabrication outputs are exported with `scripts/release-hw.sh`, which
   also checks that the schematic and board revisions agree (gerbers,
   drill, placement, BOM, schematic PDF, STEP, and the source commit) and
   published as a pre-release.

Order:
5. Download the gerber zip from the GitHub Release, open it in a viewer and
   check it against the layout.
6. Upload that exact zip to the PCB house, then clear the pre-release flag.
7. When boards arrive, record bring-up findings in `hardware/CHANGELOG.md`
   under "Unreleased" for the next revision.

Enclosure: `scripts/build-enclosure.sh` builds the STL and STEP files from
`hardware/enclosure/whisker_enclosure.py` and checks them against the
board. The files are attached to the hardware release, not committed.

## Hub release

On `develop`: bump the version, update `hub/CHANGELOG.md`, confirm tests
pass. Then merge `develop` into `main`; the hub is published as a
pre-release. Clear the flag once it is running on the main Neko.

A hub release that drops support for an older firmware protocol version
must say so in its changelog.

## App release

There is no tag. Bump `MARKETING_VERSION` in `app/project.yml` and move
the notes in `app/CHANGELOG.md` under it, merge to `develop`, then run the
TestFlight workflow on `develop` (`app/README.md`). Builds of the same
version get rising build numbers on their own.

## Fixes to a release

Make the fix on `develop`, bump the version, and merge as usual. Branch
from `main` only if `develop` holds unfinished work that cannot be
released.
