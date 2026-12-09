"""s5h.net (all.s5h.net) — self-service delist adapter.

Mechanism: the operator wants the removal request to come **from the listed
IP itself**, and then deletes the IP with a single HTTP request **instantly**.

  GET http://www.usenix.org.uk/content/rblremove     <- from the listed IP

This fits the proxy pool perfectly: each IP exits through its own proxy.

OPERATOR WARNING: more than 3 requests per day counts as a reason to re-list.
That is why EXACTLY 1 request per IP is sent, with no retries.
"""
from __future__ import annotations

import re
import subprocess

from ..config import Proxy, USER_AGENT
from .base import Provider, Result, Task

VERIFY_URL = "http://www.usenix.org.uk/content/whatismyip"
DELIST_URL = "http://www.usenix.org.uk/content/rblremove"


class S5hProvider(Provider):
    name = "s5h"
    zone = "all.s5h.net"
    requires_browser = False
    requires_own_exit_ip = True

    def check_state(self, ip: str, proxy: Proxy) -> str:
        """Is it still listed in the zone? (DNS-based, fast and definitive.)"""
        from ..net import dnsbl_lookup
        code = dnsbl_lookup(ip, self.zone)
        return f"listed:{code}" if code else "clean"

    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        # 1) verify the exit IP with the operator's own page
        head = _curl(proxy, VERIFY_URL, headers=True)
        seen = _exit_ip(head)
        if seen != task.ip:
            return Result(task, False, "verify", f"exit ip: {seen}", str(proxy))

        # DRY-RUN: exit IP verified, delist request NOT SENT
        if self.dry_run:
            return Result(task, True, "dry-run",
                          "exit ip correct, delist not sent", str(proxy))

        # 2) single request = delist (NO retries)
        out = _curl(proxy, DELIST_URL, headers=True)
        http = _status(out)
        ok = http.startswith("2")
        return Result(task, ok, "delist", f"http={http}", str(proxy))


def _curl(proxy: Proxy, url: str, timeout: int = 25,
          headers: bool = False) -> str:
    cmd = ["curl", "-sS", "-m", str(timeout), "-A", USER_AGENT,
           "-x", proxy.curl_url]
    if headers:
        cmd += ["-D", "-", "-o", "/dev/null", "-w", "|HTTP=%{http_code}"]
    cmd.append(url)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 10)
        return p.stdout or ""
    except subprocess.TimeoutExpired:
        return ""


def _exit_ip(text: str) -> str | None:
    for line in text.splitlines():
        if line.lower().startswith("ipv4:"):
            return line.split(":", 1)[1].strip()
    return None


def _status(text: str) -> str:
    m = re.search(r"\|HTTP=(\d+)", text)
    if m:
        return m.group(1)
    m = re.search(r"HTTP/[\d.]+\s+(\d+)", text)
    return m.group(1) if m else "?"
