"""Akış orkestrasyonu: IP listesi -> proxy doğrulama -> delist -> log.

Her IP için sıra aynı (ve sırayı bozma):

    1. IP'nin proxy'si havuzda var mı?        yoksa ATLA
    2. Proxy gerçekten o IP'den mi çıkıyor?    değilse ATLA  <- güvenlik
    3. provider.discover() -> kaldırma birimleri
    4. birim başına delist (http veya tarayıcı)
    5. log satırı + isteğe bağlı bekleme

2. adım kritik: yanlış proxy ile atılan delist isteği, sahibi olmadığın
bir IP'yi kaldırmaya çalışmak demek. Bazı operatörler bunu suistimal
sayar ve tüm havuzu bloklar.
"""
from __future__ import annotations

import csv
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .config import LOG_DIR, ProxyPool, ensure_dirs
from .net import verify_exit
from .providers import Provider, Result, Task
from .session import BrowserSession


@dataclass
class RunOptions:
    dry_run: bool = True
    sleep: float = 6.0
    allow_manual_captcha: bool = True
    chrome_bin: str | None = None
    log_path: str | None = None
    limit: int = 0
    skip: int = 0
    only: str | None = None
    verbose: bool = True


@dataclass
class RunReport:
    ok: list[Result] = field(default_factory=list)
    failed: list[Result] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    def print_summary(self, provider_name: str) -> None:
        print("\n" + "=" * 72)
        print(f"OZET [{provider_name}]  "
              f"basarili={len(self.ok)}  sorunlu={len(self.failed)}  "
              f"atlanan={len(self.skipped)}")
        if self.failed:
            print("\n  Sorunlu:")
            for r in self.failed[:25]:
                print(f"    {r.task} | {r.step} | {r.detail}")
        if self.skipped:
            print("\n  Atlanan:")
            for ip, why in self.skipped[:25]:
                print(f"    {ip} | {why}")
        print("=" * 72)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class Logger:
    def __init__(self, path: str | None, provider: str) -> None:
        ensure_dirs()
        self.path = path or str(LOG_DIR / f"{provider}-{time.strftime('%Y%m%d')}.csv")
        new = not os.path.exists(self.path)
        self._fh = open(self.path, "a", newline="", encoding="utf-8")
        self._w = csv.writer(self._fh)
        if new:
            self._w.writerow(["timestamp", "provider", "ip", "ref",
                              "step", "result", "proxy_user"])

    def write(self, provider: str, task: Task, step: str, result: str,
              proxy_user: str = "") -> None:
        self._w.writerow([_now(), provider, task.ip, task.ref, step,
                          result, proxy_user])
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def run(provider: Provider, ips: list[str], pool: ProxyPool,
        opts: RunOptions | None = None) -> RunReport:
    opts = opts or RunOptions()
    report = RunReport()
    logger = Logger(opts.log_path, provider.name)

    if opts.only:
        ips = [i for i in ips if i == opts.only] or [opts.only]
    if opts.skip:
        ips = ips[opts.skip:]
    if opts.limit:
        ips = ips[: opts.limit]

    print("=" * 72)
    print(f"Delist: {provider.name}  |  {len(ips)} IP  |  havuz: {pool.summary()}")
    print(f"Mod: {'DRY-RUN (gonderilmeyecek)' if opts.dry_run else '>>> GERCEK GONDERIM <<<'}")
    print("=" * 72)

    try:
        for n, ip in enumerate(ips, 1):
            print(f"\n[{n}/{len(ips)}] {ip}")
            proxy = pool.get(ip)
            if not proxy:
                print("  havuzda proxy yok -> atlandi")
                report.skipped.append((ip, "proxy yok"))
                logger.write(provider.name, Task(ip), "pool", "proxy yok")
                continue

            # 2) güvenlik kapısı
            ok, seen = verify_exit(proxy, ip)
            if not ok:
                print(f"  cikis IP dogrulanamadi (gorunen: {seen or '-'}) -> atlandi")
                report.skipped.append((ip, f"exit mismatch: {seen}"))
                logger.write(provider.name, Task(ip), "verify",
                             f"mismatch:{seen}", proxy.username)
                continue
            print(f"  cikis IP dogrulandi: {seen} ({proxy})")

            # 3) keşif
            try:
                tasks = provider.discover(ip, proxy)
            except Exception as exc:
                print(f"  discover hatasi: {exc}")
                report.failed.append(Result(Task(ip), False, "discover", str(exc)))
                continue

            if not tasks:
                print("  kaldirilabilir kayit yok (temiz veya zaten kuyrukta)")
                report.skipped.append((ip, "kayit yok/pending"))
                logger.write(provider.name, Task(ip), "discover", "kayit yok",
                             proxy.username)
                continue
            print(f"  {len(tasks)} kayit: "
                  + ", ".join(t.ref or "-" for t in tasks))

            # 4) kaldır
            session = None
            try:
                if provider.requires_browser:
                    session = BrowserSession(
                        proxy, chrome_bin=opts.chrome_bin,
                        dry_run=opts.dry_run).__enter__()
                for k, task in enumerate(tasks):
                    print(f"  - {task}")
                    try:
                        if provider.requires_browser:
                            res = provider.delist_browser(task, proxy, session)
                        else:
                            res = provider.delist_http(task, proxy)
                    except Exception as exc:
                        res = Result(task, False, "exception",
                                     f"{type(exc).__name__}: {exc}"[:150])
                    print(f"    -> {res.step}: {res.detail}")
                    (report.ok if res.ok else report.failed).append(res)
                    logger.write(provider.name, task, res.step, res.detail,
                                 proxy.username)
                    if k + 1 < len(tasks):
                        time.sleep(opts.sleep)
            finally:
                if session:
                    session.__exit__(None, None, None)

            if n < len(ips):
                time.sleep(opts.sleep)
    except KeyboardInterrupt:
        print("\n\nKULLANICI DURDURDU (Ctrl-C). Log kaydedildi.")
    finally:
        logger.close()

    print(f"\nLog: {logger.path}")
    report.print_summary(provider.name)
    return report
