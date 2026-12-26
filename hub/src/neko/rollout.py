"""Roll a firmware release out to the nodes listed on Neko.

`neko-update rollout` (hub/README.md, docs/releasing.md):

- Takes a release from GitHub, the newest unless a tag is given, with its
  manifest.json (firmware/scripts/release_files.py).
- A pre-release goes only to the nodes marked test in the node list, whose
  USB port is kept within reach; a release goes to every listed node.
- Each node gets its own variant's image, in its own slots, one node at a
  time, test nodes first. A node already running the image is skipped.
- The first node that fails stops the rollout, so a bad release goes no
  further.

The node list, /etc/neko/nodes.toml by default:

    [[node]]
    address = "E6:F2:F5:CF:46:18"
    name = "desk"          # optional, for messages
    variant = "slot"       # as in the release: slot or lamp
    test = true            # gets pre-releases
    temperature_min = 15   # optional: neko-alert notifies below 15 C
    temperature_max = 27   # and above 27 C

Nodes with the plain variant have no slot; list them only to see them
skipped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sys
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .update import (
    ALREADY,
    Slots,
    UpdateError,
    check_address,
    image_info,
    send_image,
)

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

log = logging.getLogger("neko.rollout")

DEFAULT_REPO = "kgills/maneki"
NODES_FILE = Path("/etc/neko/nodes.toml")
API = "https://api.github.com"
TAG_PREFIX = "fw-v"
VARIANT = re.compile(r"^[a-z][a-z0-9-]*$")
NODE_KEYS = {"address", "name", "variant", "test", "temperature_min", "temperature_max"}
TIMEOUT_S = 30


@dataclass(frozen=True)
class Node:
    address: str
    variant: str
    name: str = ""
    test: bool = False
    temperature_min: float | None = None  # neko-alert notifies below this
    temperature_max: float | None = None  # and above this

    @property
    def label(self) -> str:
        return f"{self.name} ({self.address})" if self.name else self.address


def load_nodes(text: str) -> list[Node]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise UpdateError(f"node list: {e}") from None
    unknown = set(data) - {"node"}
    if unknown:
        raise UpdateError(f"node list: unknown {', '.join(sorted(unknown))}")
    entries = data.get("node", [])
    if not isinstance(entries, list):
        raise UpdateError("node list: write each node as [[node]]")
    nodes = []
    for i, entry in enumerate(entries, 1):
        where = f"node list, node {i}"
        unknown = set(entry) - NODE_KEYS
        if unknown:
            raise UpdateError(f"{where}: unknown {', '.join(sorted(unknown))}")
        if not isinstance(entry.get("address"), str):
            raise UpdateError(f"{where}: address missing")
        variant = entry.get("variant")
        if not isinstance(variant, str) or not VARIANT.match(variant):
            raise UpdateError(f"{where}: variant missing or not a variant name")
        test = entry.get("test", False)
        name = entry.get("name", "")
        if not isinstance(test, bool) or not isinstance(name, str):
            raise UpdateError(f"{where}: test is true or false, name is text")
        limits = []
        for key in ("temperature_min", "temperature_max"):
            limit = entry.get(key)
            if limit is not None and (
                isinstance(limit, bool) or not isinstance(limit, int | float)
            ):
                raise UpdateError(f"{where}: {key} is a number of degrees C")
            limits.append(None if limit is None else float(limit))
        low, high = limits
        if low is not None and high is not None and low >= high:
            raise UpdateError(f"{where}: temperature_min must be below temperature_max")
        nodes.append(
            Node(check_address(entry["address"]), variant, name, test, low, high)
        )
    addresses = [node.address for node in nodes]
    for address in addresses:
        if addresses.count(address) > 1:
            raise UpdateError(f"node list: {address} listed twice")
    return nodes


@dataclass(frozen=True)
class Asset:
    url: str
    digest: str | None  # "sha256:<hex>", given by GitHub


@dataclass(frozen=True)
class Release:
    tag: str
    prerelease: bool
    assets: dict[str, Asset]


def parse_release(obj: dict) -> Release:
    assets = {
        asset["name"]: Asset(asset["browser_download_url"], asset.get("digest"))
        for asset in obj.get("assets", [])
    }
    return Release(obj["tag_name"], bool(obj.get("prerelease")), assets)


def choose_release(releases: list[dict], tag: str | None) -> Release:
    """The firmware release with this tag, or the newest one.

    GitHub lists releases newest first. Drafts are never chosen.
    """
    firmware = [
        r
        for r in releases
        if not r.get("draft") and str(r.get("tag_name", "")).startswith(TAG_PREFIX)
    ]
    if tag is not None:
        firmware = [r for r in firmware if r["tag_name"] == tag]
        if not firmware:
            raise UpdateError(f"no firmware release {tag}")
    if not firmware:
        raise UpdateError("no firmware release yet")
    return parse_release(firmware[0])


@dataclass(frozen=True)
class Step:
    node: Node
    variant: dict | None  # the manifest's entry, or None if skipped
    reason: str = ""


def plan(nodes: list[Node], release: Release, manifest: dict) -> list[Step]:
    """What happens to each node, test nodes first."""
    if manifest.get("tag") != release.tag:
        raise UpdateError(f"manifest is for {manifest.get('tag')}, not {release.tag}")
    steps = []
    for node in sorted(nodes, key=lambda n: not n.test):
        variant = manifest.get("variants", {}).get(node.variant)
        if release.prerelease and not node.test:
            steps.append(Step(node, None, "pre-release: test nodes only"))
        elif variant is None:
            steps.append(Step(node, None, f"no {node.variant} build in this release"))
        elif not variant.get("slot_every"):
            steps.append(Step(node, None, "no connection slot: update over USB"))
        else:
            steps.append(Step(node, variant))
    return steps


def describe(step: Step) -> str:
    kind = "test node, " if step.node.test else ""
    if step.variant is None:
        return f"{step.node.label}: {kind}{step.node.variant}: skip, {step.reason}"
    return f"{step.node.label}: {kind}{step.node.variant}: send {step.variant['bin']}"


def http_get(url: str, accept: str = "application/octet-stream") -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "neko-update"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read()


def fetch_releases(repo: str, get: Callable[..., bytes] = http_get) -> list[dict]:
    url = f"{API}/repos/{repo}/releases?per_page=30"
    return json.loads(get(url, "application/vnd.github+json"))


def fetch_asset(
    release: Release, name: str, get: Callable[..., bytes] = http_get
) -> bytes:
    asset = release.assets.get(name)
    if asset is None:
        raise UpdateError(f"{release.tag} has no {name}")
    data = get(asset.url)
    if asset.digest:
        kind, _, expected = asset.digest.partition(":")
        if kind == "sha256" and hashlib.sha256(data).hexdigest() != expected:
            raise UpdateError(f"{name}: download damaged (SHA-256 differs)")
    return data


def fetch_image(release: Release, variant: dict, get=http_get) -> bytes:
    data = fetch_asset(release, variant["bin"], get)
    if image_info(data).sha256.hex() != variant["image_sha256"]:
        raise UpdateError(f"{variant['bin']}: not the image the manifest names")
    return data


TAG = re.compile(r"^fw-v[0-9A-Za-z.-]{1,40}$")
REQUEST_KEYS = {"tag", "requested_by", "requested"}


def read_request(path: Path) -> tuple[str, str | None]:
    """The tag and requester in a rollout request file, which is then removed.

    The file comes from neko-api, which runs unprivileged, so everything in
    it is checked; it is removed first so that the path unit that started
    this run does not start another.
    """
    try:
        text = path.read_text()
    finally:
        path.unlink(missing_ok=True)
    try:
        request = json.loads(text)
    except ValueError:
        raise UpdateError("rollout request: not JSON") from None
    if not isinstance(request, dict) or set(request) - REQUEST_KEYS:
        raise UpdateError("rollout request: unexpected contents")
    tag = request.get("tag")
    if not isinstance(tag, str) or not TAG.match(tag):
        raise UpdateError("rollout request: not a firmware tag")
    by = request.get("requested_by")
    if by is not None and (not isinstance(by, str) or len(by) > 200):
        raise UpdateError("rollout request: bad requested_by")
    return tag, by


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Progress:
    """The rollout's state, written to a JSON file for neko-api to show."""

    def __init__(self, path: Path | None, requested_by: str | None = None):
        self.path = path
        self.status = {
            "tag": None,
            "prerelease": None,
            "requested_by": requested_by,
            "state": "running",
            "started": now_iso(),
            "finished": None,
            "error": None,
            "nodes": [],
        }
        self.write()

    def planned(self, release: Release, steps: list[Step]) -> None:
        self.status["tag"] = release.tag
        self.status["prerelease"] = release.prerelease
        self.status["nodes"] = [
            {
                "address": step.node.address,
                "name": step.node.name or None,
                "variant": step.node.variant,
                "test": step.node.test,
                "state": "waiting" if step.variant else "skipped",
                "detail": step.reason or None,
            }
            for step in steps
        ]
        self.write()

    def node(self, address: str, state: str, detail: str | None = None) -> None:
        for node in self.status["nodes"]:
            if node["address"] == address:
                node["state"] = state
                node["detail"] = detail
        self.write()

    def finish(self, error: str | None = None) -> None:
        self.status["state"] = "failed" if error else "done"
        self.status["error"] = error
        self.status["finished"] = now_iso()
        self.write()

    def write(self) -> None:
        if self.path is None:
            return
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.status, indent=2) + "\n")
        temporary.chmod(0o644)
        temporary.replace(self.path)


def command_rollout(args, watcher_for, get=None, send=None) -> int:
    """neko-update rollout: see the module's description."""
    status_file = getattr(args, "status_file", None)
    request = getattr(args, "request", None)
    progress = None
    try:
        requested_by = None
        if request is not None:
            args.tag, requested_by = read_request(Path(request))
        progress = Progress(None if args.dry_run else status_file, requested_by)
        code, error = run_rollout(args, watcher_for, progress, get, send)
    except (UpdateError, OSError, ValueError) as e:
        if progress is None:
            progress = Progress(status_file)
        progress.finish(str(e))
        raise
    progress.finish(error)
    return code


def run_rollout(args, watcher_for, progress, get=None, send=None):
    """The rollout itself: (exit code, error or None)."""
    get = get or http_get
    send = send or send_image
    # Keep printed lines in order with the log, also when piped.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    nodes = load_nodes(Path(args.nodes).read_text())
    release = choose_release(fetch_releases(args.repo, get), args.tag)
    kind = "pre-release" if release.prerelease else "release"
    print(f"{release.tag} ({kind})")
    manifest = json.loads(fetch_asset(release, "manifest.json", get))
    steps = plan(nodes, release, manifest)
    progress.planned(release, steps)
    for step in steps:
        print(describe(step))
    todo = [step for step in steps if step.variant is not None]
    if args.dry_run or not todo:
        return 0, None
    images = {}
    for step in todo:
        name = step.variant["bin"]
        if name not in images:
            images[name] = fetch_image(release, step.variant, get)
    done = []
    for step in todo:
        slots = Slots(step.variant["slot_every"], args.listener, args.tries)
        progress.node(step.node.address, "working")
        try:
            with watcher_for(step.node.address) as watcher:
                result = send(
                    watcher,
                    step.node.address,
                    images[step.variant["bin"]],
                    slots,
                    allow_downgrade=args.allow_downgrade,
                )
        except UpdateError as e:
            progress.node(step.node.address, "failed", str(e))
            left = [s.node.label for s in todo[len(done) + 1 :]]
            print(f"{step.node.label}: FAILED: {e}", file=sys.stderr)
            if left:
                print(f"stopped; not tried: {', '.join(left)}", file=sys.stderr)
            return 1, f"{step.node.label}: {e}"
        word = "already runs it" if result == ALREADY else "updated"
        progress.node(step.node.address, "already" if result == ALREADY else "updated")
        print(f"{step.node.label}: {word}")
        done.append(step)
    print(f"{release.tag}: {len(done)} node(s) running it")
    return 0, None
