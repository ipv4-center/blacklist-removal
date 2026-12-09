# Sorun Giderme

[English](troubleshooting.md) · [Türkçe](troubleshooting-tr.md)

## Kurulum / genel

| Belirti | Sebep | Çözüm |
|---|---|---|
| `ModuleNotFoundError: websocket` | Bağımlılık kurulu değil | `pip install -r requirements.txt` |
| `Chrome bulunamadı` | Chrome kurulu değil / farklı yolda | Kur veya `export BLREMOVAL_CHROME="/yol/Google Chrome"` |
| `proxy gateway adresi bilinmiyor` | TSV'de gateway tanımı yok | Dosyaya `# gateway: host` satırı ekle veya `--gateway host` ver |
| `proxy kimlik dosyası yok` | `data/proxy-creds.tsv` henüz yok | `python -m blremoval init-creds --from <tablo>` |
| `bilinmeyen sağlayıcı` | Yazım hatası | `--help` çıktısındaki `choices` listesine bak |

---

## Proxy / çıkış IP

### `TUTMUYOR  gorunen: timeout/ulasilamadi`

Proxy portu ölü ya da sağlayıcı IP'ni engellemiş.

```bash
# tek bir proxy'yi ham olarak dene
python - <<'PY'
from blremoval.config import load_pool
from blremoval.net import curl_via
pool = load_pool("data/proxy-creds.tsv")
p = pool.get("203.0.113.10")
print(repr(curl_via(p.curl_url, "https://api.ipify.org", timeout=15))[:200])
PY
```

- Boş/timeout → port ölü. Sağlayıcıdan yeni port iste.
- **Farklı IP dönüyorsa** havuz eşlemen yanlış: o IP'yi delist etmeye
  çalışma, listeden çıkar.

> Doğrulama toplam ~40 sn ile sınırlıdır (ölü proxy'de 3 uç nokta ×
> tekrar deneme ile 150+ sn çalmasını engellemek için). Çok yavaş bir
> havuzda `verify_exit(..., budget=90)` verebilirsin.

### `verify` çok yavaş

Paralellik varsayılan 8:

```bash
python -m blremoval verify --all --workers 20
```

### Chrome açılıyor ama sayfa boş / proxy hatası

`--proxy-bypass-list` bozulmuş olabilir. CDP portu proxy'den geçerse
tarayıcı kontrol edilemez. `blremoval/browser.py` içindeki
`--proxy-bypass-list=127.0.0.1;localhost` satırını kaldırma.

### Chrome birden fazla pencere açtı / kapanmadı

Ctrl-C ile kesinti sonrası süreç artığı kalabilir:

```bash
pkill -f "remote-debugging-port=19"
rm -rf /var/folders/*/*/T/blremoval_*        # macOS geçici profilleri
```

---

## Delist

### `Nice try, but thats not the way we roll nowadays.`

DroneBL reddi. **Parantez içindeki kodu oku:**

| Kod | Sebep | Çözüm |
|---|---|---|
| `(REF)` | `Referer` yok | Linke **tıklayarak** git (`click_link`), `navigate` ile değil |
| `(SES)` | Oturum/çerez yok | Önce `/lookup?ip=` sayfasını aç |

Ayrıntı: [provider-notes.md](provider-notes.md)

### `link yok (muhtemelen zaten pending/aktif değil)`

Bu **çoğu zaman başarıdır.** Lookup tablosunda "Remove" sütunu `pending
removal` veya `listing not active` ise link yoktur; zaten kaldırılmış ya da
kuyruktadır. Ayırt et:

```bash
python - <<'PY'
from blremoval.config import load_pool
from blremoval.providers import get
pool = load_pool("data/proxy-creds.tsv")
p = get("dronebl")
print(p.check_state("203.0.113.70", pool.get("203.0.113.70")))
# 'not active' -> kalkmış | 'pending' -> kuyrukta | 'listed' -> tekrar dene
PY
```

### `captcha otomatik gecilmedi (--no-ask)`

`--no-ask` kapalıysa araç Chrome'u öne getirir ve token'ı 30 dk kollar —
**ENTER gerekmez**, captcha'yı çözdüğün an devam eder.

Sürekli manuel captcha alıyorsan proxy havuzun Google'ın güven
eşiğinin altında. Çözüm: daha temiz (konut/residential) çıkış IP'leri,
`--sleep` artır (6 → 15 sn), aynı anda tek Chrome ile git.

### `submit: belirsiz`

Yanıt metni tanıdık değil. Gerçek yanıtı gör:

```bash
python -m blremoval delist --provider dronebl --ips data/ips.txt \
       --only 203.0.113.10 --go
# terminalde sayfa metninin ilk 120 karakteri loglanır
```

Sonucu `data/logs/*.csv` dosyasından da inceleyebilirsin.

### Dry-run'a rağmen istek gitti

Bu bir **bug**. Adaptör `self.dry_run` kontrolünü atlamış demek. İlgili
`delist_http` / `delist_browser` fonksiyonunun başına ekle:

```python
if self.dry_run:
    return Result(task, True, "dry-run", "gonderilmedi", str(proxy))
```

### `recheck` hâlâ listeli gösteriyor ama sağlayıcı "kalktı" diyor

İki ayrı doğruluk var:

| Kontrol | Ne söyler |
|---|---|
| `recheck` (DNS) | Zone hâlâ IP'yi yayınlıyor mu |
| `check_state()` (web) | Operatörün arayüzünde kaydın durumu |

DroneBL'de talep alınınca arayüz `pending` der ama **DNS hâlâ listelidir**;
onaydan sonra düşer (1 gün–1 hafta). Bu beklenen davranış.

Tersine, s5h'ta etki anındadır: `recheck --provider s5h` sonucu hemen
gösterir.

### `recheck` hiç değişmiyor

Bazı resolver'lar negatif sonucu agresif önbelleğe alır. Farklı resolver
ile doğrula:

```bash
dig +short 115.113.0.203.dnsbl.dronebl.org @1.1.1.1
dig +short 115.113.0.203.all.s5h.net @8.8.8.8
```

---

## Güvenlik notları

- `data/proxy-creds.tsv` **commit edilmez** (`.gitignore` kapsar, mod `600`).
  Yanlışlıkla commit ettiysen: `git rm --cached` **yetmez**, geçmişi
  temizle ve şifreleri **değiştir**.
- Loglar yalnızca proxy kullanıcı adını içerir; şifre yazılmaz.
- Çıkış IP doğrulama üçüncü taraf uç noktalarına yalnızca IP bilgini
  gönderir. Hassasiyet varsa kendi `whatismyip` sunucunu `config.py`'de
  tek satırla kullan.
