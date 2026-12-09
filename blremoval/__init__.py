"""blremoval — DNSBL delist and verification toolkit.

A provider-independent core (proxy pool, DNS verification, browser driver) +
thin per-provider adapters (`providers/`).

Because the problem is one where everyone must exit through their own proxy,
the whole flow is built on an "IP -> proxy" mapping.
"""

__version__ = "1.1.0"
__all__ = ["__version__"]
