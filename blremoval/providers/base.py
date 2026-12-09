"""Sağlayıcı (DNSBL operatörü) adaptörlerinin ortak arayüzü.

Yeni bir liste eklemek = bu sınıftan türeyip 4 şeyi doldurmak:
`name`, `zone`, `requires_browser`, ve `delist()` / `check_state()`.

`providers/` altındaki örnekler iki farklı mekanizmayı gösterir:

  * s5h     → self-service, tek HTTP isteği, tarayıcı gerekmez, ANINDA etki
  * dronebl → insan onaylı form, reCAPTCHA, tarayıcı şart, günler sürer
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..config import Proxy
from ..net import verify_exit


@dataclass
class Task:
    """Tek bir kaldırma birimi: bir IP (bazen bir incident)."""

    ip: str
    ref: str = ""            # incident ID vb.; yoksa boş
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
        mark = "OK " if self.ok else "HATA"
        return f"[{mark}] {self.task} | {self.step} | {self.detail}"


class Provider:
    """Bir DNSBL operatörü için delist adaptörü.

    Sınıflandırma:
      requires_browser=False → `delist_http` uygulanır (curl yeterli)
      requires_browser=True  → `delist_browser` uygulanır (Chrome + CDP)
    """

    name: str = ""
    zone: str = ""                       # örn. "all.s5h.net"
    requires_browser: bool = False
    #: kaldırma talebinin IP'nin KENDİ çıkışından gelmesi zorunlu mu?
    requires_own_exit_ip: bool = True
    #: True iken HİÇBİR sağlayıcı gerçek istek göndermez (prova modu)
    dry_run: bool = False

    def __init__(self, notes: str = "", submitter_name: str = "",
                 submitter_email: str = "", dry_run: bool = False) -> None:
        self.notes = notes
        self.submitter_name = submitter_name
        self.submitter_email = submitter_email
        self.dry_run = dry_run

    # -------------------------------------------------- keşif
    def discover(self, ip: str, proxy: Proxy) -> list[Task]:
        """Bu IP için hangi kaldırma birimleri var? (incident listesi vb.)

        Varsayılan: IP'nin kendisi tek bir birimdir.
        """
        return [Task(ip=ip)]

    def check_state(self, ip: str, proxy: Proxy) -> str:
        """Sağlayıcının kendi web arayüzünden durum okur.

        Dönüş serbest metin: 'listed', 'pending', 'not active', 'error' ...
        DNS doğrulaması (`net.dnsbl_lookup`) bundan bağımsızdır ve her
        zaman çalışır; bu metod ek bilgi sağlar.
        """
        return ""

    # -------------------------------------------------- delist
    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        raise NotImplementedError

    def delist_browser(self, task: Task, proxy: Proxy, session) -> Result:
        raise NotImplementedError

    # -------------------------------------------------- ortak kapı
    def guard_exit_ip(self, task: Task, proxy: Proxy,
                      log: Callable[[str], None] = print) -> tuple[bool, str]:
        """Bu görevin proxy'si gerçekten task.ip'den çıkıyor mu?

        ZORUNLU GÜVENLİK KAPISI. Yanlış proxy ile delist isteği atmak,
        sahibi olmadığın bir IP'yi kaldırmaya çalışmak demektir; bazı
        operatörler bunu suistimal sayar.
        """
        if not self.requires_own_exit_ip:
            return True, ""
        ok, seen = verify_exit(proxy, task.ip)
        if not ok:
            log(f"  çıkış IP doğrulanamadı (görünen: {seen or '-'}, "
                f"beklenen: {task.ip})")
        return ok, seen or ""
