"""Firmware releases and rollouts, for neko-api.

neko-api runs unprivileged, but a rollout needs root (it stops the
listener). So the API only writes a request file; the neko-rollout.path
unit sees it and starts neko-rollout.service as root, which runs
`neko-update rollout --request ... --status-file ...`. That checks the
request, removes it and writes its progress to the status file, which the
API reads back (hub/README.md).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .rollout import (
    TAG,
    UpdateError,
    choose_release,
    fetch_asset,
    fetch_releases,
    http_get,
    plan,
)
from .update import version_key

ROLLOUT_DIR = Path("/var/lib/neko/rollout")
ROLLOUT_UNIT = "neko-rollout.service"
CACHE_S = 600  # GitHub allows 60 unauthenticated requests an hour
MAX_RELEASES = 10


def unit_active(run: Callable[..., subprocess.CompletedProcess] = subprocess.run):
    """Whether the rollout service is running now."""
    try:
        result = run(
            ["systemctl", "is-active", ROLLOUT_UNIT],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.stdout.strip() in ("active", "activating")


class Releases:
    """Firmware releases from GitHub, kept for CACHE_S."""

    def __init__(self, repo: str, get=None, clock: Callable[[], float] = time.time):
        self.repo = repo
        self.get = get or http_get
        self.clock = clock
        self._lock = threading.Lock()
        self._releases: tuple[float, list[dict]] | None = None
        self._manifests: dict[str, dict] = {}

    def releases(self) -> list[dict]:
        with self._lock:
            if self._releases and self.clock() - self._releases[0] < CACHE_S:
                return self._releases[1]
        releases = fetch_releases(self.repo, self.get)
        with self._lock:
            self._releases = (self.clock(), releases)
        return releases

    def manifest(self, release) -> dict:
        # A release's files do not change once published.
        with self._lock:
            if release.tag in self._manifests:
                return self._manifests[release.tag]
        manifest = json.loads(fetch_asset(release, "manifest.json", self.get))
        with self._lock:
            self._manifests[release.tag] = manifest
        return manifest


def release_summary(release: dict) -> dict:
    return {
        "tag": release["tag_name"],
        "prerelease": bool(release.get("prerelease")),
        "published": release.get("published_at"),
        "url": release.get("html_url"),
        "notes": release.get("body") or "",
    }


def node_action(step, running: str | None, version: str | None):
    """What a rollout would do to the node: send, current or skip, and why.

    The rollout itself compares the image in the node's slot, and sends
    nothing to a node that already has it; this guesses the same from the
    version the node reports, so the app does not offer to send it.
    """
    if not step.variant:
        return "skip", step.reason or None
    if running and version:
        try:
            if version_key(running) == version_key(version):
                return "current", f"already runs {running}"
            if version_key(running) > version_key(version):
                return "skip", f"runs a newer version, {running}"
        except UpdateError:
            pass  # an odd version string: let the rollout decide
    return "send", None


class Firmware:
    """What the firmware endpoints answer."""

    def __init__(
        self,
        releases: Releases,
        nodes: Callable[[], list],
        running: Callable[[], dict[str, str | None]],
        rollout_dir: Path = ROLLOUT_DIR,
        active: Callable[[], bool] = unit_active,
    ):
        self.releases = releases
        self.nodes = nodes  # the node list, as rollout.Node
        self.running = running  # address -> firmware reported
        self.dir = rollout_dir
        self.active = active
        self._lock = threading.Lock()

    @property
    def request_file(self) -> Path:
        return self.dir / "request.json"

    @property
    def status_file(self) -> Path:
        return self.dir / "status.json"

    def overview(self) -> dict:
        """Recent releases, what the newest would do, and the rollout."""
        answer = {"releases": [], "newest": None, "error": None}
        try:
            raw = self.releases.releases()
            firmware = [
                r
                for r in raw
                if not r.get("draft") and str(r.get("tag_name", "")).startswith("fw-v")
            ]
            answer["releases"] = [release_summary(r) for r in firmware[:MAX_RELEASES]]
            if firmware:
                answer["newest"] = self.plan_for(choose_release(raw, None))
        except (UpdateError, OSError, ValueError) as e:
            answer["error"] = f"releases not read: {e}"
        answer["rollout"] = self.rollout()
        return answer

    def plan_for(self, release) -> dict:
        running = self.running()
        manifest = self.releases.manifest(release)
        steps = plan(self.nodes(), release, manifest)
        nodes = []
        for step in steps:
            reports = running.get(step.node.address)
            action, reason = node_action(step, reports, manifest.get("version"))
            nodes.append(
                {
                    "address": step.node.address,
                    "name": step.node.name or None,
                    "variant": step.node.variant,
                    "test": step.node.test,
                    "action": action,
                    "reason": reason,
                    "running": reports,
                }
            )
        return {"tag": release.tag, "prerelease": release.prerelease, "nodes": nodes}

    def rollout(self) -> dict | None:
        """The current or last rollout, as its status file says."""
        if self.request_file.exists():
            try:
                request = json.loads(self.request_file.read_text())
            except (OSError, ValueError):
                request = {}
            return {"state": "requested", "tag": request.get("tag"), "nodes": []}
        try:
            status = json.loads(self.status_file.read_text())
        except FileNotFoundError:
            return None
        except ValueError:
            return {"state": "unknown", "error": "status file unreadable"}
        if status.get("state") == "running" and not self.active():
            # Killed, or the Pi restarted, before it could say how it ended.
            status["state"] = "interrupted"
        return status

    def request(self, body: bytes, login: str) -> tuple[int, dict]:
        """Ask for a rollout of the release whose tag is in the body."""
        try:
            tag = json.loads(body).get("tag")
        except (ValueError, AttributeError):
            return 400, {"error": 'send {"tag": "fw-vX.Y.Z"}'}
        if not isinstance(tag, str) or not TAG.match(tag):
            return 400, {"error": "not a firmware tag"}
        try:
            choose_release(self.releases.releases(), tag)
        except UpdateError as e:
            return 404, {"error": str(e)}
        except (OSError, ValueError) as e:
            return 502, {"error": f"releases not read: {e}"}
        with self._lock:
            current = self.rollout()
            if current and current.get("state") in ("requested", "running"):
                return 409, {"error": "a rollout is already under way"}
            request = {
                "tag": tag,
                "requested_by": login,
                "requested": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            self.dir.mkdir(mode=0o750, parents=True, exist_ok=True)
            temporary = self.dir / "request.tmp"
            temporary.write_text(json.dumps(request) + "\n")
            os.replace(temporary, self.request_file)
        return 202, {"state": "requested", "tag": tag}
