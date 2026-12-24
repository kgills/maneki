"""Neko, the Maneki hub."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("neko")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "unknown"
