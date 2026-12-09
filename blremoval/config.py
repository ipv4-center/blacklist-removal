"""Yapılandırma, yol sabitleri ve proxy kimlik bilgisi yükleme.

Kimlik bilgileri ASLA kaynak koda gömülmez. Tek kaynak: bir TSV dosyası
(`data/proxy-creds.tsv`, repo dışında tutulur / .gitignore'da).

TSV biçimi (sekme ayrımlı, `#` ile başlayan satırlar yorum):

    # exit_ip       port    username            password
    203.0.113.10    14822   pool_user_a1b2c3    secret123
    203.0.113.11    14823   pool_user_d4e5f6    secret456

Ayrıca `blremoval init-creds` komutu, proxy sağlayıcından aldığın
"IP, port, kullanıcı, şifre" tablosunu bu biçime çevirir.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- yollar
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("BLREMOVAL_DATA", REPO_ROOT / "data"))
LOG_DIR = DATA_DIR / "logs"

DEFAULT_CREDS = DATA_DIR / "proxy-creds.tsv"
DEFAULT_IPS = DATA_DIR / "ips.txt"
DEFAULT_NOTES = DATA_DIR / "notes.txt"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Çıkış IP'sini geri yansıtan genel uç noktalar. Kendi sunucun varsa onu
# tercih et (hız + gizlilik); dış servise IP bilgisi dışında veri gitmez.
EXIT_IP_ECHO_URLS = [
    "http://www.usenix.org.uk/content/whatismyip",
    "https://api.ipify.org",
    "https://ifconfig.me/ip",
]


@dataclass
class Proxy:
    """Tek bir çıkış IP'sinin proxy erişim bilgisi."""

    exit_ip: str
    port: int
    username: str
    password: str
    gateway: str
    label: str = ""

    @property
    def curl_url(self) -> str:
        """curl -x için 'user:pass@host:port'."""
        return f"{self.username}:{self.password}@{self.gateway}:{self.port}"

    def __str__(self) -> str:  # asla şifre gösterme
        return f"{self.exit_ip} via {self.gateway}:{self.port} ({self.username})"

    def __repr__(self) -> str:
        return f"Proxy({self.exit_ip}, {self.gateway}:{self.port})"


@dataclass
class ProxyPool:
    """exit_ip -> Proxy eşlemesi. Bir IP'nin proxy'siyle çıkmak zorundadır."""

    gateway: str
    proxies: dict[str, Proxy] = field(default_factory=dict)
    source: str = ""

    def __len__(self) -> int:
        return len(self.proxies)

    def __contains__(self, ip: object) -> bool:
        return ip in self.proxies

    def get(self, ip: str) -> Proxy | None:
        return self.proxies.get(ip)

    def ips(self) -> list[str]:
        return sorted(self.proxies, key=_ip_key)

    def missing(self, ips: list[str]) -> list[str]:
        """Havuzda karşılığı olmayan IP'ler — bunlara istek atılmamalı."""
        return [ip for ip in ips if ip not in self.proxies]

    def summary(self) -> str:
        return f"{len(self)} proxy | gateway {self.gateway} | {self.source}"


def _ip_key(ip: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in ip.split("."))
    except ValueError:
        return (999, 999, 999, 999)


def load_pool(path: str | os.PathLike[str] = DEFAULT_CREDS,
              gateway: str | None = None) -> ProxyPool:
    """TSV dosyasından proxy havuzu yükler.

    `gateway` verilmezse dosyanın ilk satırındaki `# gateway: host`
    yorumundan ya da `BLREMOVAL_GATEWAY` ortam değişkeninden okunur.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(
            f"proxy kimlik dosyası yok: {p}\n"
            f"Oluşturmak için: python -m blremoval init-creds --from <tablo>")

    found: dict[str, Proxy] = {}
    gw_from_file = ""
    with open(p, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            stripped = line.strip()
            if stripped.startswith("# gateway:"):
                gw_from_file = stripped.split(":", 1)[1].strip()
                continue
            if not stripped or stripped.startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) < 4:
                cols = stripped.split()
            if len(cols) < 4:
                continue
            exit_ip, port, user, pw = (c.strip() for c in cols[:4])
            if not _looks_like_ip(exit_ip):
                continue
            found[exit_ip] = Proxy(
                exit_ip=exit_ip, port=int(port), username=user, password=pw,
                gateway=gateway or gw_from_file or "",
                label=cols[4].strip() if len(cols) > 4 else "")

    gw = gateway or gw_from_file or os.environ.get("BLREMOVAL_GATEWAY", "")
    if not gw:
        raise ValueError(
            "proxy gateway adresi bilinmiyor. TSV dosyasına "
            "'# gateway: ornek-proxy-host' ekle veya --gateway kullan.")
    for pr in found.values():
        pr.gateway = gw

    return ProxyPool(gateway=gw, proxies=found, source=str(p))


def _looks_like_ip(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    return all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)


def read_ips(path: str | os.PathLike[str]) -> list[str]:
    """IP listesi okur: düz txt (satır başına IP) veya CSV ('ip' sütunu).

    Yorum satırları ve boş satırlar yok sayılır.
    """
    p = Path(path)
    raw = [l.strip() for l in open(p, encoding="utf-8") if l.strip()]
    if p.suffix.lower() == ".csv":
        rows = list(csv.DictReader(open(p, encoding="utf-8")))
        if rows and "ip" in rows[0]:
            return [r["ip"].strip() for r in rows if r.get("ip", "").strip()]
    return [l for l in raw if not l.startswith("#") and _looks_like_ip(l)]


def write_ips(path: str | os.PathLike[str], ips: list[str], header: str = "") -> None:
    Path(path).write_text(
        (f"# {header}\n" if header else "") + "\n".join(ips) + "\n",
        encoding="utf-8")


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
