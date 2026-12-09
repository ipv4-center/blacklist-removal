"""Ağ yardımcıları: yerel proxy köprüsü, çıkış IP doğrulama, DNSBL sorgusu.

Bu modül sağlayıcıdan bağımsızdır. Kritik tasarım kararı:

    Bir IP'yi ancak O IP'NIN KENDİ PROXY'SİNDEN çıkarak temsil edebilirsin.

Birçok delist mekanizması (s5h gibi) "talep listelenmiş IP'den gelsin"
şartı koşar; DroneBL gibi formlar ise reCAPTCHA token'ının geldiği IP'yi
kontrol eder. Bu yüzden havuzdaki yanlış bir proxy ile istek atmak,
yanlış bir IP'yi delist etmeye çalışmak anlamına gelir. Bunu `verify_exit`
görev başına zorunlu bir kapı olarak engeller.
"""
from __future__ import annotations

import base64
import select
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .config import EXIT_IP_ECHO_URLS, Proxy, USER_AGENT

HDR_END = b"\r\n\r\n"
CHUNK = 65536


# ------------------------------------------------------------ köprü (bridge)
def _pipe(a: socket.socket, b: socket.socket) -> None:
    try:
        while True:
            try:
                r, _, _ = select.select([a], [], [], 120)
            except OSError:
                return
            if not r:
                return
            try:
                data = a.recv(CHUNK)
            except OSError:
                return
            if not data:
                return
            try:
                b.sendall(data)
            except OSError:
                return
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_WR)
            except OSError:
                pass


def _relay(client: socket.socket, up: socket.socket) -> None:
    t1 = threading.Thread(target=_pipe, args=(client, up), daemon=True)
    t2 = threading.Thread(target=_pipe, args=(up, client), daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    for s in (client, up):
        try:
            s.close()
        except OSError:
            pass


class Bridge:
    """127.0.0.1:<port> -> üst proxy (Proxy-Authorization ekleyerek).

    Chrome `--proxy-server` parametresinde kullanıcı adı/şifre kabul
    etmez. Bu köprü kimlik doğrulamayı tarayıcı adına ekler, böylece
    tarayıcı seçilen çıkış IP'sinin proxy'sinden çıkar.
    """

    def __init__(self, proxy: Proxy, listen_port: int) -> None:
        self.proxy = proxy
        self.auth = b"Basic " + base64.b64encode(
            f"{proxy.username}:{proxy.password}".encode())
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", listen_port))
        self.sock.listen(128)
        self.listen_port = listen_port
        self.running = True

    @property
    def endpoint(self) -> str:
        return f"127.0.0.1:{self.listen_port}"

    def _handle(self, client: socket.socket) -> None:
        try:
            client.settimeout(120)
            buf = b""
            while HDR_END not in buf and len(buf) < 65536:
                data = client.recv(CHUNK)
                if not data:
                    client.close()
                    return
                buf += data
            if HDR_END not in buf:
                client.close()
                return

            head, rest = buf.split(HDR_END, 1)
            lines = head.split(b"\r\n")
            # tarayıcının gönderdiği (eksik/yanlış) auth'u bizimkiyle değiştir
            keep = [l for l in lines[1:]
                    if not l.lower().startswith(b"proxy-authorization:")]
            newhead = b"\r\n".join(
                [lines[0], b"Proxy-Authorization: " + self.auth] + keep) + HDR_END

            up = socket.create_connection(
                (self.proxy.gateway, self.proxy.port), timeout=25)
            up.sendall(newhead)

            if lines[0].split(b" ")[0].upper() == b"CONNECT":
                resp = b""
                while HDR_END not in resp:
                    data = up.recv(CHUNK)
                    if not data:
                        break
                    resp += data
                if b"200" in resp.split(HDR_END, 1)[0]:
                    client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    _relay(client, up)
                    return
                client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                client.close()
                up.close()
                return

            up.sendall(rest)
            _relay(client, up)
        except Exception:
            try:
                client.close()
            except OSError:
                pass

    def start(self) -> threading.Thread:
        def serve() -> None:
            while self.running:
                try:
                    conn, _ = self.sock.accept()
                except OSError:
                    return
                threading.Thread(target=self._handle, args=(conn,),
                                 daemon=True).start()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        time.sleep(0.4)
        return thread

    def stop(self) -> None:
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "Bridge":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


def free_port(start: int, span: int = 400) -> int:
    """Dinlemeye uygun boş bir yerel port bul."""
    for port in range(start, start + span):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    raise RuntimeError(f"{start}..{start + span} arasında boş port yok")


# ------------------------------------------------------------ çıkış IP
def _parse_exit_ip(text: str) -> str | None:
    """Farklı uç noktaların çıktısından IPv4 adresini çıkarır."""
    for line in text.splitlines():
        low = line.lower()
        if low.startswith("ipv4:"):
            return line.split(":", 1)[1].strip()
    for token in text.replace(",", " ").split():
        parts = token.split(".")
        if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255
                                   for p in parts):
            return token
    return None


def curl_via(proxy_url: str, url: str, timeout: int = 25,
             headers: bool = False) -> str:
    """curl ile proxy üzerinden istek. Header'ları da döndürür (headers=True)."""
    cmd = ["curl", "-sS", "-m", str(timeout), "-A", USER_AGENT, "-x", proxy_url]
    if headers:
        cmd += ["-D", "-", "-o", "/dev/null"]
    cmd.append(url)
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout + 10)
        return out.stdout or ""
    except subprocess.TimeoutExpired:
        return ""


def verify_exit(proxy: Proxy, expected: str, retries: int = 2,
                timeout: int = 12, budget: float = 40.0
                ) -> tuple[bool, str | None]:
    """Proxy'nin gerçekten `expected` IP'sinden çıkıp çıkmadığını doğrular.

    Birden fazla uç noktayı dener. Toplam süre `budget` ile sınırlıdır:
    ölü bir proxy'de 3 uç nokta × 2 deneme × 25 sn = ~150 sn çalmasını
    engeller (gerçek gözlem: havuzdaki bazı portlar ölü olabiliyor).

    Uç noktalara ulaşılamazsa (hepsi timeout) (False, None) döner;
    çağıran bu durumda IP'yi ATLAMALI — tahminle delist yapılmaz.
    """
    deadline = time.time() + budget
    seen_any: str | None = None
    for attempt in range(retries):
        for url in EXIT_IP_ECHO_URLS:
            left = deadline - time.time()
            if left <= 1:
                return False, seen_any
            out = curl_via(proxy.curl_url, url,
                           timeout=int(min(timeout, left)),
                           headers=not url.endswith("ipify.org"))
            seen = _parse_exit_ip(out)
            if seen == expected:
                return True, seen
            if seen:
                # uç nokta çalışıyor ama IP farklı -> kesin uyumsuzluk
                return False, seen
            seen_any = seen_any or "timeout/ulasilamadi"
        if time.time() < deadline - 2:
            time.sleep(1.0 + attempt)
    return False, seen_any


# ------------------------------------------------------------ DNSBL sorgusu
def dnsbl_lookup(ip: str, zone: str, timeout: float = 3.0) -> str | None:
    """IP zone'da listeliyse yanıt kodunu (örn '127.0.0.2'), değilse None döner.

    Standart DNSBL sorgusu: ters çevrilmiş IP + zone A kaydı.
    """
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        rev = ".".join(reversed(ip.split(".")))
        return socket.gethostbyname(f"{rev}.{zone}")
    except Exception:
        return None
    finally:
        socket.setdefaulttimeout(old)


def scan(ips: list[str], zones: dict[str, str],
         workers: int = 20) -> list[dict]:
    """Tüm IP'leri tüm zone'larda paralel sorgular.

    Dönüş: [{'ip', 'provider': {ad: kod}, 'listed': [ad], 'clean': bool}]
    """
    def one(ip: str) -> dict:
        results = {name: dnsbl_lookup(ip, zone) for name, zone in zones.items()}
        listed = [name for name, code in results.items() if code]
        return {"ip": ip, "provider": results, "listed": listed,
                "clean": not listed}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, ips))
