# Yeni Sağlayıcı (DNSBL) Ekleme

[English](adding-a-provider.md) · [Türkçe](adding-a-provider-tr.md)

Yeni bir blacklist desteklemek için **tek dosya** yazman yeterli. CLI'a,
runner'a veya tarayıcı katmanına dokunmazsın.

---

## 0. Önce keşif yap

Kod yazmadan önce sağlayıcının kaldırma akışını **elle** incele:

```bash
# 1) Zone doğru mu? (IP 203.0.113.115 örneği)
dig +short 115.113.0.203.<zone>

# 2) Kaldırma sayfası ne istiyor? (form alanları, captcha, referer)
#    Tarayıcının geliştirici araçlarında "Network" sekmesini aç ve
#    kaldırma akışını elle tamamla; POST edilen alanları not et.

# 3) Talep hedef IP'den gelmek zorunda mı?
#    Genelde evet. Emin olmak için kendi IP'n olmayan bir proxy ile dene;
#    reddediyorsa zorunlu demektir.
```

Şu 5 sorunun cevabı adaptörün iskeletini belirler:

| Soru | Belirlediği şey |
|---|---|
| Tarayıcı gerekiyor mu (captcha/JS)? | `requires_browser` |
| Talep hedef IP'den gelmeli mi? | `requires_own_exit_ip` |
| Kayıt başına mı, IP başına mı? | `discover()` içeriği |
| Kaç tane kaldırılabilir birim var? | `discover()` çoklu kayıt |
| İstek limiti var mı? | adaptörde sert sınır |

---

## 1. Dosyayı oluştur

`blremoval/providers/ornek.py`:

```python
"""Ornek DNSBL (dnsbl.ornek.example) — <tarayıcı gerektirir mi, gerekmez mi>.

Mekanizma: <2-3 cümleyle operatörün kaldırma akışı>

Tuzağım:
  <bulduğun pürüzü buraya yaz; bir sonraki okuyan sen olacaksın>
"""
from __future__ import annotations

from ..config import Proxy
from .base import Provider, Result, Task


class OrnekProvider(Provider):
    name = "ornek"
    zone = "dnsbl.ornek.example"
    requires_browser = False        # captcha varsa True
    requires_own_exit_ip = True

    def discover(self, ip: str, proxy: Proxy) -> list[Task]:
        """Bu IP için kaldırılacak birimleri listeler.

        Zaten kuyrukta / zaten kalkmış kayıtları BURADA ele; aksi hâlde
        tekrar tekrar talep gönderirsin.
        """
        return [Task(ip=ip)]

    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        if self.dry_run:            # <- UNUTMA
            return Result(task, True, "dry-run", "gonderilmedi", str(proxy))
        ...
        return Result(task, ok, "delist", detay, str(proxy))
```

## 2. Kaydet

`blremoval/providers/__init__.py`:

```python
from .ornek import OrnekProvider

REGISTRY: dict[str, type[Provider]] = {
    DroneblProvider.name: DroneblProvider,
    S5hProvider.name: S5hProvider,
    OrnekProvider.name: OrnekProvider,      # <- bu kadar
}
```

`--provider ornek` otomatik olarak `scan`, `delist`, `recheck`'te görünür.

---

## 3. Hangi arayüzü kullanacaksın?

### HTTP akışı (`requires_browser = False`)

```python
from ..net import curl_via

def delist_http(self, task, proxy):
    if self.dry_run:
        return Result(task, True, "dry-run", "gonderilmedi", str(proxy))
    out = curl_via(proxy.curl_url, self.DELIST_URL, timeout=25)
    ok = "removed" in out.lower()
    return Result(task, ok, "delist", out[:120], str(proxy))
```

### Tarayıcı akışı (`requires_browser = True`)

`session` nesnesi köprü + Chrome + CDP'yi tek elde toplar:

```python
def delist_browser(self, task, proxy, session):
    cdp = session.cdp

    cdp.goto(f"{BASE}/lookup?ip={task.ip}")

    # REFERER GEREKEN YERLERDE navigate DEĞİL click_link KULLAN
    if not cdp.click_link(f'a[href="/remove?id={task.ref}"]'):
        return Result(task, False, "link", "link yok", str(proxy))

    if not session.fill_form({"name": self.submitter_name,
                              "email": self.submitter_email,
                              "notes": self.notes}):
        return Result(task, False, "fill", "alan yok", str(proxy))

    state, err = session.solve_recaptcha()      # captcha + manuel devir
    if err:
        return Result(task, False, "captcha", err, str(proxy))

    if session.dry_run:
        return Result(task, True, "dry-run", f"token {state['token_len']}", str(proxy))

    session.click_submit()
    return Result(task, "tesekkur" in cdp.body_text().lower(),
                  "submit", cdp.body_text()[:120], str(proxy))
```

`session` API'si:

| Metot | Ne yapar |
|---|---|
| `session.cdp` | Ham CDP istemcisi (`goto`, `evaljs`, `body_text`, `human_click`, `click_link`, `wait_for`) |
| `session.fill_form({ad: deger})` | Native setter ile doldurur (React uyumlu) |
| `session.solve_recaptcha()` | reCAPTCHA v2; otomatik geçmezse kullanıcıya sorar |
| `session.click_submit()` | `input[name=ok]` / `button[type=submit]` |
| `session.dry_run` | Prova modu bayrağı |

Form alan adların varsayılandan farklıysa `DEFAULT_SELECTOR`'ı geç:

```python
session.selector = "form#x input[name={name}], form#x textarea[name={name}]"
```

---

## 4. Test sırası

**Asla doğrudan gerçek gönderimle test etme.**

```bash
# 1) zone doğrulama
python -m blremoval scan --provider ornek --ips data/ips.txt

# 2) keşif: hangi birimleri buluyor? (yanlışsa hiçbir şey gönderilmez)
python -m blremoval delist --provider ornek --ips data/ips.txt --only 203.0.113.10

# 3) dry-run uçtan uca (captcha dahil, submit yok)
python -m blremoval delist --provider ornek --ips data/ips.txt --only 203.0.113.10

# 4) TEK IP ile gerçek gönderim, sonucu elle doğrula
python -m blremoval delist --provider ornek --ips data/ips.txt --only 203.0.113.10 --go

# 5) sonra toplu
python -m blremoval delist --provider ornek --ips data/ips.txt --go
```

---

## Sık yapılan hatalar

| Hata | Sonuç | Doğrusu |
|---|---|---|
| `self.dry_run`'ı kontrol etmemek | Prova modu **gerçek istek gönderir** | Her `delist_*` fonksiyonunun başında kontrol et |
| `Page.navigate` ile forma gitmek | `Nice try` / referer reddi | `session.cdp.click_link(...)` |
| `discover()`'ı her zaman 1 kayıt döndürmek | Çok kayıtlı IP'ler eksik kalır | Kaynağı gerçekten parse et |
| Zaten `pending` kayda tekrar göndermek | Operatör spam sayar | `discover()` içinde ele |
| Hata durumunda tekrar denemek | İstek limitini aşarsın | Limiti adaptörde sert sınırla |
| Şifreyi loga yazmak | Kimlik sızıntısı | `Result(..., str(proxy))` kullan — `__str__` şifreyi gizler |
| `Result.ok`'u HTTP 200'e göre vermek | Reddedilen sayfa da 200 döner | Yanıt **metnindeki** kabul ifadesini ara |
