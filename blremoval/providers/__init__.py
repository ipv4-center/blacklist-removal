"""Registered providers.

To add a new list:
  1. create a new module under `providers/`, subclass `Provider`
  2. add it to the `REGISTRY` below
  3. verify its zone with `python -m blremoval scan`, then add the delist part

You don't touch anything on the CLI side; `--provider` shows up automatically.
"""
from __future__ import annotations

from .base import Provider, Result, Task
from .dronebl import DroneblProvider
from .s5h import S5hProvider

REGISTRY: dict[str, type[Provider]] = {
    DroneblProvider.name: DroneblProvider,
    S5hProvider.name: S5hProvider,
}


def get(name: str, **kwargs) -> Provider:
    cls = REGISTRY.get(name.lower())
    if not cls:
        raise SystemExit(
            f"unknown provider: {name}. "
            f"valid: {', '.join(sorted(REGISTRY))}")
    return cls(**kwargs)


def all_zones() -> dict[str, str]:
    """{name: zone} for the scan/recheck DNS query."""
    return {cls.name: cls.zone for cls in REGISTRY.values() if cls.zone}


__all__ = ["Provider", "Task", "Result", "REGISTRY", "get", "all_zones"]
