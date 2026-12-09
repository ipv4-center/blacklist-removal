"""Shared interface for provider (DNSBL operator) adapters.

Adding a new list = subclass this and fill in 4 things:
`name`, `zone`, `requires_browser`, and `delist()` / `check_state()`.

The examples under `providers/` show two different mechanisms:

  * s5h     -> self-service, one HTTP request, no browser, INSTANT effect
  * dronebl -> human-approved form, reCAPTCHA, browser required, takes days
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..config import Proxy
from ..net import verify_exit


@dataclass
class Task:
    """A single removal unit: an IP (sometimes an incident)."""

    ip: str
    ref: str = ""            # incident ID etc.; empty if none
    note: str = ""

    def __str__(self) -> str:
        return f"{self.ip}" + (f" #{self.ref}" if self.ref else "")


@dataclass
class Result:
    task: Task
    ok: bool
    step: str
    detail: str = ""
    proxy: str = ""

    def __str__(self) -> str:
        mark = "OK " if self.ok else "FAIL"
        return f"[{mark}] {self.task} | {self.step} | {self.detail}"


class Provider:
    """A delist adapter for one DNSBL operator.

    Classification:
      requires_browser=False -> implement `delist_http` (curl is enough)
      requires_browser=True  -> implement `delist_browser` (Chrome + CDP)
    """

    name: str = ""
    zone: str = ""                       # e.g. "all.s5h.net"
    requires_browser: bool = False
    #: must the removal request come from the IP'S OWN exit?
    requires_own_exit_ip: bool = True
    #: when True, NO provider sends a real request (rehearsal mode)
    dry_run: bool = False

    def __init__(self, notes: str = "", submitter_name: str = "",
                 submitter_email: str = "", dry_run: bool = False) -> None:
        self.notes = notes
        self.submitter_name = submitter_name
        self.submitter_email = submitter_email
        self.dry_run = dry_run

    # -------------------------------------------------- discovery
    def discover(self, ip: str, proxy: Proxy) -> list[Task]:
        """Which removal units exist for this IP? (incident list etc.)

        Default: the IP itself is a single unit.
        """
        return [Task(ip=ip)]

    def check_state(self, ip: str, proxy: Proxy) -> str:
        """Reads the state from the provider's own web UI.

        Returns free text: 'listed', 'pending', 'not active', 'error' ...
        DNS verification (`net.dnsbl_lookup`) is independent of this and
        always works; this method provides extra information.
        """
        return ""

    # -------------------------------------------------- delist
    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        raise NotImplementedError

    def delist_browser(self, task: Task, proxy: Proxy, session) -> Result:
        raise NotImplementedError

    # -------------------------------------------------- shared gate
    def guard_exit_ip(self, task: Task, proxy: Proxy,
                      log: Callable[[str], None] = print) -> tuple[bool, str]:
        """Does this task's proxy really exit as task.ip?

        MANDATORY SAFETY GATE. Sending a delist request through the wrong
        proxy means trying to remove an IP you don't own; some operators
        treat this as abuse.
        """
        if not self.requires_own_exit_ip:
            return True, ""
        ok, seen = verify_exit(proxy, task.ip)
        if not ok:
            log(f"  exit IP not verified (seen: {seen or '-'}, "
                f"expected: {task.ip})")
        return ok, seen or ""
