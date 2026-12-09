"""s5h.net (all.s5h.net) — self-service delist adaptörü.

Mekanizma: operatör, kaldırma talebinin **listelenmiş IP'nin kendisinden**
gelmesini ister ve o zaman tek bir HTTP isteğiyle IP'yi **anında** siler.

  GET http://www.usenix.org.uk/content/rblremove     <- listelenmiş IP'den

Bu, proxy havuzu ile mükemmel uyuyor: her IP kendi proxy'sinden çıkar.

OPERATÖR UYARISI: günde 3'ten fazla istek yeniden bloklanma sebebi sayılıyor.
Bu yüzden IP başına TAM 1 istek gönderilir, tekrar deneme yapılmaz.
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
        """Zone'da hâlâ listeli mi? (DNS tabanlı, hızlı ve kesin.)"""
        from ..net import dnsbl_lookup
        code = dnsbl_lookup(ip, self.zone)
        return f"listed:{code}" if code else "clean"

    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        # 1) çıkış IP'sini operatörün kendi sayfasıyla doğrula
        head = _curl(proxy, VERIFY_URL, headers=True)
        seen = _exit_ip(head)
        if seen != task.ip:
            return Result(task, False, "verify", f"exit ip: {seen}", str(proxy))

        # DRY-RUN: çıkış IP doğrulandı, delist isteği GÖNDERİLMEDİ
        if self.dry_run:
            return Result(task, True, "dry-run",
                          "exit ip dogru, delist gonderilmedi", str(proxy))

        # 2) tek istek = delist (tekrar deneme YOK)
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
