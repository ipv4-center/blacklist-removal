"""blremoval komut satırı.

  python -m blremoval init-creds --from proxyler.tsv --gateway 1.2.3.4
  python -m blremoval verify --ip 203.0.113.10
  python -m blremoval scan  --ips data/ips.txt
  python -m blremoval delist --provider s5h --ips data/ips.txt
  python -m blremoval delist --provider dronebl --ips data/ips.txt --go
  python -m blremoval recheck --ips data/ips.txt --watch 300
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, providers
from .config import (DATA_DIR, DEFAULT_CREDS, DEFAULT_IPS, DEFAULT_NOTES,
                     load_pool, read_ips, write_ips)
from .net import dnsbl_lookup, scan, verify_exit
from .runner import RunOptions, run


# ---------------------------------------------------------------- ortak
def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--creds", default=str(DEFAULT_CREDS),
                   help="proxy kimlik TSV dosyasi (vars: data/proxy-creds.tsv)")
    p.add_argument("--gateway", default=None,
                   help="proxy sunucusu (TSV içinde '# gateway:' ile de verilir)")


def _pool(args) -> "object":
    pool = load_pool(args.creds, gateway=args.gateway)
    if not len(pool):
        sys.exit("proxy havuzu bos — init-creds ile olustur")
    return pool


# ---------------------------------------------------------------- init-creds
def cmd_init_creds(a) -> None:
    """Proxy sağlayıcı tablosundan kimlik dosyası üretir.

    Girdi: sekme veya boşluk ayrımlı; kolonlar esnek. Aranan alanlar:
      çıkış IP (veya 'IP'), port, kullanıcı, şifre
    Sağlayıcının "Proxy String" kolonu varsa (user:pass@gw:port) o da yeter.
    """
    rows = []
    gateway_hint = ""
    for raw in Path(a.source).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.lower().startswith(("ip, port", "port\tçıkış",
                                                "port\texit")):
            continue
        cols = line.split("\t") if "\t" in line else line.split()
        rec = _parse_proxy_row(cols)
        if not rec:
            continue
        exit_ip, port, user, pw, gw = rec
        gateway_hint = gateway_hint or gw
        rows.append((exit_ip, port, user, pw))

    if not rows:
        sys.exit("hiç kayıt çıkarılamadı — girdi biçimini kontrol et")

    gateway = a.gateway or gateway_hint
    if not gateway:
        sys.exit("gateway bulunamadı: --gateway ile ver")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# blremoval proxy kimlik dosyasi — HASSAS, paylasma!\n")
        fh.write(f"# gateway: {gateway}\n")
        fh.write("# exit_ip\tport\tusername\tpassword\n")
        for exit_ip, port, user, pw in rows:
            if exit_ip in seen:
                continue
            seen.add(exit_ip)
            fh.write(f"{exit_ip}\t{port}\t{user}\t{pw}\n")
    out.chmod(0o600)

    print(f"{len(seen)} proxy kaydi yazildi -> {out} (chmod 600)")
    print(f"gateway: {gateway}")
    print("\nSONRAKİ ADIM — çıkmış IP'lerin gerçekten eşleştiğini doğrula:")
    print(f"  python -m blremoval verify --all")
    print("\nBu dosyayı ASLA commit etme; .gitignore kapsıyor.")


def _parse_proxy_row(cols: list[str]):
    """Farklı sağlayıcı tablo biçimlerinden (ip, port, user, pass, gw) çıkarır."""
    ip = port = user = pw = gw = ""

    # 'user:pass@gateway:port' biçimindeki proxy string'i en güvenilir ipucu
    for c in cols:
        if "@" in c and ":" in c:
            try:
                creds, hostport = c.rsplit("@", 1)
                user, _, pw = creds.partition(":")
                gw, _, port = hostport.partition(":")
            except ValueError:
                continue

    def is_ip(v: str) -> bool:
        parts = v.split(".")
        return len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255
                                       for p in parts)

    ips = [c for c in cols if is_ip(c)]
    if ips:
        # çıkış IP'si genelde gateway'den farklı olandır
        cand = [x for x in ips if x != gw]
        ip = cand[0] if cand else ips[0]
    if not port:
        for c in cols:
            if c.isdigit() and 1 <= int(c) <= 65535:
                port = c
                break
    if not user:
        for c in cols:
            if "_" in c and not is_ip(c) and "@" not in c:
                user = c
                break
    if not pw:
        for c in cols:
            if len(c) >= 8 and c.isalnum() and not is_ip(c) and c != user:
                pw = c
                break
    if not (ip and port and user and pw):
        return None
    return ip, port, user, pw, gw


# ---------------------------------------------------------------- verify
def cmd_verify(a) -> None:
    """Her proxy'nin gerçekten kendi IP'sinden çıkıp çıkmadığını doğrular.

    Delist'ten ÖNCE çalıştırılması gereken komut bu. Yanlış eşleşme =
    yanlış IP'ye istek atmak.
    """
    pool = _pool(a)
    ips = read_ips(a.ips) if a.ips else pool.ips()
    if a.all:
        ips = pool.ips()
    if a.only:
        ips = [i for i in ips if i == a.only] or [a.only]
    if a.limit:
        ips = ips[: a.limit]

    print(f"{len(ips)} proxy doğrulanıyor (gateway {pool.gateway}, "
          f"{a.workers} paralel)\n")

    def one(ip: str):
        proxy = pool.get(ip)
        if not proxy:
            return ip, False, "havuzda proxy yok"
        ok, seen = verify_exit(proxy, ip)
        return ip, ok, ("OK" if ok else f"gorunen: {seen or '-'}")

    good, bad = [], []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for n, (ip, ok, msg) in enumerate(ex.map(one, ips), 1):
            print(f"[{n}/{len(ips)}] {ip:<16} {'OK' if ok else 'TUTMUYOR'}"
                  f"{'' if ok else '  ' + msg}")
            (good if ok else bad).append(ip if ok else (ip, msg))

    print(f"\n=== OZET ===  dogru={len(good)}  bozuk={len(bad)}")
    if bad:
        print("Bozuk/eşleşmeyen kayıtlar delist sırasında ZORUNLU olarak atlanır.")
        if a.out:
            write_ips(a.out, good, "dogrulanmis proxy cikis IP'leri")
            print(f"Doğru olanlar yazıldı: {a.out}")
        sys.exit(1)


# ---------------------------------------------------------------- scan
def cmd_scan(a) -> None:
    """IP'leri DNSBL zone'larında sorgular (proxy GEREKTİRMEZ)."""
    zones = providers.all_zones()
    if a.provider:
        zones = {k: v for k, v in zones.items() if k in a.provider}
    ips = read_ips(a.ips)
    print(f"{len(ips)} IP x {len(zones)} zone: {', '.join(zones.values())}\n")

    rows = scan(ips, zones, workers=a.workers)
    listed = [r for r in rows if not r["clean"]]
    clean = [r for r in rows if r["clean"]]

    for r in rows:
        if r["clean"]:
            continue
        detail = ", ".join(f"{k}={r['provider'][k]}" for k in r["listed"])
        print(f"  LISTELI {r['ip']:<16} {detail}")

    print(f"\n=== OZET ===  listeli={len(listed)}  temiz={len(clean)}")
    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["ip"] + list(zones))
            for r in rows:
                w.writerow([r["ip"]] + [r["provider"].get(k) or "" for k in zones])
        print(f"Yazildi: {out}")
    if a.listed_out and listed:
        write_ips(a.listed_out, [r["ip"] for r in listed],
                  "taranan ve listeli bulunan IP'ler")
        print(f"Listeli IP'ler: {a.listed_out}")


# ---------------------------------------------------------------- delist
def cmd_delist(a) -> None:
    notes = Path(a.notes).read_text(encoding="utf-8").strip() if a.notes else ""
    provider = providers.get(a.provider, notes=notes,
                             submitter_name=a.name, submitter_email=a.email,
                             dry_run=not a.go)

    ips = read_ips(a.ips)
    pool = _pool(a)
    missing = pool.missing(ips)
    if missing:
        print(f"UYARI: {len(missing)} IP'nin proxy'si havuzda yok, "
              f"atlanacak: {', '.join(missing[:8])}"
              f"{' ...' if len(missing) > 8 else ''}\n")

    run(provider, ips, pool, RunOptions(
        dry_run=not a.go, sleep=a.sleep, chrome_bin=a.chrome_bin,
        log_path=a.log, limit=a.limit, skip=a.skip, only=a.only,
        allow_manual_captcha=not a.no_ask))

    if not a.go:
        print("\nGerçek gönderim için --go ekle.")


# ---------------------------------------------------------------- recheck
def cmd_recheck(a) -> None:
    """Delist sonrası canlı DNS doğrulaması; isteğe bağlı sürekli izleme."""
    zones = providers.all_zones()
    if a.provider:
        zones = {k: v for k, v in zones.items() if k in a.provider}
    ips = read_ips(a.ips)

    while True:
        rows = scan(ips, zones, workers=a.workers)
        still = [r for r in rows if not r["clean"]]
        print(f"\n{time.strftime('%H:%M:%S')}  toplam={len(rows)}  "
              f"listeli={len(still)}  temiz={len(rows) - len(still)}")
        for name in zones:
            hits = [r["ip"] for r in still if name in r["listed"]]
            if hits:
                print(f"  {name}: {len(hits)} -> " + ", ".join(hits[:20])
                      + (" ..." if len(hits) > 20 else ""))
        if a.out:
            with open(a.out, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["ip"] + list(zones) + ["status"])
                for r in rows:
                    w.writerow([r["ip"]]
                               + [r["provider"].get(k) or "" for k in zones]
                               + ["clean" if r["clean"] else "listed"])
        if not a.watch:
            break
        if not still:
            print("\nTum IP'ler temiz, izlemeyi birakiyorum.")
            break
        time.sleep(a.watch)


# ---------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="blremoval",
        description="DNSBL delist ve dogrulama araci (her IP kendi proxy'sinden)")
    ap.add_argument("--version", action="version", version=f"blremoval {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init-creds",
                       help="proxy saglayici tablosundan kimlik dosyasi uret")
    p.add_argument("--from", dest="source", required=True,
                   help="saglayicidan kopyalanan tablo (TSV/txt)")
    p.add_argument("--gateway", default=None, help="proxy sunucusu adresi")
    p.add_argument("--out", default=str(DEFAULT_CREDS))
    p.set_defaults(func=cmd_init_creds)

    p = sub.add_parser("verify",
                       help="her proxy'nin kendi IP'sinden ciktigini dogrula")
    _add_common(p)
    p.add_argument("--ips", default=None)
    p.add_argument("--all", action="store_true", help="havuzdaki tum proxyler")
    p.add_argument("--only")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--workers", type=int, default=8,
                   help="paralel dogrulama sayisi (vars: 8)")
    p.add_argument("--out", default=None, help="dogrulananlari bu dosyaya yaz")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("scan", help="IP'leri DNSBL zone'larinda sorgula")
    p.add_argument("--ips", default=str(DEFAULT_IPS))
    p.add_argument("--provider", action="append", choices=list(providers.REGISTRY))
    p.add_argument("--workers", type=int, default=20)
    p.add_argument("--out", default=None)
    p.add_argument("--listed-out", default=None,
                   help="listeli bulunanlari bu dosyaya yaz (delist girdisi)")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("delist", help="kaldirma talebi gonder")
    _add_common(p)
    p.add_argument("--provider", required=True,
                   choices=list(providers.REGISTRY))
    p.add_argument("--ips", default=str(DEFAULT_IPS))
    p.add_argument("--notes", default=str(DEFAULT_NOTES),
                   help="form aciklama metni dosyasi")
    p.add_argument("--name", default="", help="basvuran adi (form)")
    p.add_argument("--email", default="", help="basvuran e-posta (form)")
    p.add_argument("--go", action="store_true",
                   help=">>> GERCEK GONDERIM (varsayilan: dry-run) <<<")
    p.add_argument("--sleep", type=float, default=6.0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--skip", type=int, default=0)
    p.add_argument("--only")
    p.add_argument("--no-ask", action="store_true",
                   help="captcha otomatik gecmezse IP'yi atla")
    p.add_argument("--chrome-bin", default=None)
    p.add_argument("--log", default=None)
    p.set_defaults(func=cmd_delist)

    p = sub.add_parser("recheck", help="delist sonrasi canli DNS kontrolu")
    p.add_argument("--ips", default=str(DEFAULT_IPS))
    p.add_argument("--provider", action="append", choices=list(providers.REGISTRY))
    p.add_argument("--watch", type=int, default=0, help="N sn'de bir tekrarla")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_recheck)

    return ap


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
