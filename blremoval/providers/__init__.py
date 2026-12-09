"""Kayıtlı sağlayıcılar.

Yeni liste eklerken:
  1. `providers/` altına yeni modül aç, `Provider`'dan türet
  2. aşağıdaki `REGISTRY`'ye ekle
  3. `python -m blremoval scan` ile zone'unu doğrula, sonra delist ekle

CLI tarafında hiçbir yere dokunman gerekmez; `--provider` otomatik görünür.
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
            f"bilinmeyen sağlayıcı: {name}. "
            f"Geçerli: {', '.join(sorted(REGISTRY))}")
    return cls(**kwargs)


def all_zones() -> dict[str, str]:
    """scan/recheck'in DNS sorgusu için {ad: zone}."""
    return {cls.name: cls.zone for cls in REGISTRY.values() if cls.zone}


__all__ = ["Provider", "Task", "Result", "REGISTRY", "get", "all_zones"]
