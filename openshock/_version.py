from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("openshock")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "0.0.0"
