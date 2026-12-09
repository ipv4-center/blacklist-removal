# Nasıl Çalışır

[English](how-it-works.md) · [Türkçe](how-it-works-tr.md)

## 1. DNSBL mantığı (30 saniye)

Bir DNSBL, "şüpheli IP" listesini DNS üzerinden yayınlayan bir servistir.
Sorgu, IP'nin ters çevrilmiş hâlinin zone'a eklenmiş A kaydıdır:

```
IP:     203.0.113.115
Sorgu:  115.113.0.203.dnsbl.dronebl.org  →  A kaydı
```

Yanıt gelirse IP listelidir. Yanıt kodu genelde **sebep** taşır:

| Yanıt | Anlamı |
|---|---|
| `127.0.0.2` | spam kaynağı (jenerik) |
| `127.0.0.13` | brute force / dictionary attack |
| `127.0.0.17` | botnet / crawler |
| `127.0.0.<n>` | zone'a özgü sınıf kodu |

`scan` ve `recheck` komutları **tam olarak bunu yapar** — sadece DNS
sorgusu, hiçbir sağlayıcıya HTTP isteği gitmez, proxy gerekmez.

> **Önemli:** DNS yanıtı *listelenme sebebini* verir, *kaydın
> silinip silinmediğini* her zaman yansıtmayabilir (TTL ve operatörün
> kendi arayüzündeki durum ayrımı). Bu yüzden `delist` sonrası hem
> `recheck` (DNS) hem de `provider.check_state()` (sağlayıcının web
> arayüzü) birlikte okunmalıdır.

---

## 2. İki farklı delist mekanizması

### A) Self-service HTTP (örnek: s5h)

Operatör, kaldırma talebinin **listelenmiş IP'nin kendisinden** gelen tek
bir HTTP isteğiyle kaydı anında siler:

```
GET http://<operatör>/rblremove        <- listelenmiş IP'den gelmeli
```

Özellikleri:
- Tarayıcı gerekmez, `curl` yeter
- Etki **anında**
- **Ama:** talep yanlış IP'den gelirse işe yaramaz
- **Ama:** operatörler sık isteği cezalandırır (günde 3+ = yeniden
  bloklanma). Bu yüzden IP başına **tam 1 istek**, tekrar deneme yok.

Kod: [`blremoval/providers/s5h.py`](../blremoval/providers/s5h.py)

### B) İnsan onaylı form + captcha (örnek: DroneBL)

Her kaydın bir incident ID'si vardır ve kaldırma formu:

1. **referer kontrolü** yapar
2. **reCAPTCHA v2** ister
3. Talebi **gönüllü incelemesine** sokar (saatler–günler)

Özellikleri:
- Tarayıcı **şart** (token dışarıdan üretilemez)
- Etki **anında değil**
- Aynı IP'nin **birden fazla kaydı** olabilir; hepsi kaldırılmalı

Kod: [`blremoval/providers/dronebl.py`](../blremoval/providers/dronebl.py)

---

## 3. Proxy havuzu zorunluluğu (aracın kalbi)

Her iki mekanizma da aynı şarta bağlı: **talep, hedef IP'nin kendisinden
gelmeli.**

```
250 IP'lik bir blok  =  250 ayrı çıkış IP'si  =  250 proxy kimliği
```

Bu yüzden akış "IP → proxy" eşlemesi üzerine kurulu ve şu sıra **sabittir**:

```
┌─ IP ──────────────────────────────────────────────────────┐
│ 1. havuzda proxy var mı?              yoksa ATLA          │
│ 2. proxy gerçekten bu IP'den mi       değilse ATLA        │
│    çıkıyor?  (harici whatismyip)      ← İHLAL EDİLEMEZ    │
│ 3. provider.discover()  → kaldırma birimleri              │
│ 4. delist (http | tarayıcı)                               │
│ 5. log + bekleme                                          │
└───────────────────────────────────────────────────────────┘
```

### Neden 2. adım atlanamaz?

Yanlış proxy ile atılan bir delist isteği, **sahibi olmadığın bir IP'yi**
kaldırmaya çalışmak demek. Sonuçları:

- Operatör bunu suistimal sayar → **tüm havuz bloklanır**
- Gerçek sahibi habersizken kaydı silinen IP, tekrar listelendiğinde
  senin talebin yüzünden gecikir
- DroneBL gibi formlarda reCAPTCHA token'ının IP'si hedefle
  eşleşmediği için zaten reddedilirsin

### Çıkış IP doğrulaması nasıl yapılıyor?

`verify_exit()` proxy üzerinden IP'ni geri yansıtan genel uç noktalara
gider ve dönen adresi hedefle karşılaştırır:

```python
EXIT_IP_ECHO_URLS = [
    "http://www.usenix.org.uk/content/whatismyip",   # 'IPv4: x.y.z.w' header'ı
    "https://api.ipify.org",
    "https://ifconfig.me/ip",
]
```

Üç uç nokta **yedek** olarak tutulur: biri bakımdaysa akış ölmesin.
Hiçbirine ulaşılamazsa sonuç `(False, None)`'dır ve IP **atlanır** —
araç tahminle delist yapmaz.

Kendi uç noktanı kullanmak daha hızlı ve daha gizlidir; `config.py`
içindeki listeye kendi adresini ekle:

```python
EXIT_IP_ECHO_URLS = ["https://ip-sorgu.seniz.example/"]
```

### Ölü proxy gerçeği

Gerçek bir çalıştırmada 75 proxy'lik havuzun bir portu tamamen ölüydü
(`timeout`). Doğrulama olmasaydı o IP'ye istek **hiç gitmeyecek**, sessizce
yanlış sonuç üretilecekti. `verify` komutu bundan dolayı delist'ten önce
çalıştırılmalıdır:

```bash
python -m blremoval verify --all --out data/ips.txt
```

---

## 4. Tarayıcı otomasyonu

`--proxy-server` parametresi Chrome'da kullanıcı adı/şifre **kabul etmez.**
Bu yüzden yerel bir köprü (`Bridge`) devreye girer:

```
Chrome ──> 127.0.0.1:<rastgele port> ──> üst proxy (Proxy-Authorization eklenir) ──> hedef
              (Bridge)                        (gateway:port)
```

Köprü hem düz HTTP hem `CONNECT` (HTTPS) tünellerini taşır. Chrome'a
`--proxy-bypass-list=127.0.0.1;localhost` verilir; aksi hâlde CDP portu da
proxy'den geçmeye çalışır ve tarayıcı kontrol edilemez hâle gelir.

Tarayıcı her IP için **taze profille** açılır: önceki IP'nin cookie'si
sonraki IP'nin talebine sızmaz. İş bitince profil silinir.

CDP (Chrome DevTools Protocol) ham olarak kullanılır; Selenium/Playwright
gibi ağır bağımlılık yoktur. Tek harici paket `websocket-client`.

### Formu doldurmak

`input`/`textarea` değerleri doğrudan `el.value = x` ile set edilirse
çerçeve tabanlı formlar (React vb.) değişikliği görmez. Bu yüzden native
setter çağrılır ve sonra `input` + `change` olayları tetiklenir:

```js
var desc = Object.getOwnPropertyDescriptor(el.constructor.prototype, 'value');
desc.set.call(el, v);
el.dispatchEvent(new Event('input', { bubbles: true }));
```

### reCAPTCHA v2 davranışı

Kod, checkbox'a **insan hareketi taklidiyle** tıklar (yaklaşma hareketi →
basım → bırakım). Deneyim:

| Gözlem | Sonuç |
|---|---|
| Kaliteli proxy havuzu | Checkbox **tek tıkla** geçiyor, görsel meydan okuma hiç gelmiyor (27/27) |
| Ucuz datacenter havuzu | Görsel meydan okuma beklenmeli → manuel devir |

Token üretildiğinde `#g-recaptcha-response` alanı dolar. Araç bu alanı
0.7 sn aralıkla kollar.

### Manuel captcha devri

Google meydan okuma açarsa:

1. Chrome penceresi **öne getirilir** (macOS'ta `osascript`)
2. Terminalde uyarı basılır
3. Kullanıcı **ENTER'A BASMAZ** — token üretildiği anda akış
   **kendiliğine** devam eder ve submit'e basılır
4. Üst sınır 30 dk; aşılırsa IP atlanır, sonraki IP'ye geçilir

`--no-ask` ile bu devir kapatılır: captcha otomatik geçmezse IP atlanır
(kimsenin beklemesi gerekmeyen toplu çalıştırmalar için).

---

## 5. Dry-run neden varsayılan?

Delist talepleri **geri alınamaz** ve operatörler tekrar tekrar aynı
kayıt için gelen talepleri hoş karşılamaz. Bir selector hatası veya yanlış
IP listesiyle 250 çöp talep göndermek, o bloğun gelecekteki taleplerini
zorlaştırır.

Bu yüzden `--go` olmayan hiçbir komut sağlayıcıya kaldırma isteği
göndermez; çıkış IP doğrulaması ve sayfa açılışları hariç her şey prova
edilir.

> Geçmişte yaşanan bir bug: dry-run modunda `s5h` adaptörünün `delist_http`
> fonksiyonu bayrağı kontrol etmiyordu ve gerçek istek gönderdi. Artık
> `Provider.dry_run` **temel sınıfta** ve adaptörler bunu kontrol etmek
> zorunda. Yeni adaptör yazarken bu bayrağa saygı duymayı unutma.

---

## 6. Loglama

Her çalıştırma `data/logs/<sağlayıcı>-<tarih>.csv` dosyasına yazar:

> Çalışma zamanı çıktıları ve log alanları **İngilizcedir** (varsayılan dil).

```
timestamp,provider,ip,ref,step,result,proxy_user
2026-12-09 09:31:02 UTC,dronebl,203.0.113.70,10190674,submit,accepted,pool_user_x
```

`step` değerleri: `pool`, `verify`, `discover`, `link`, `form`, `fill`,
`captcha`, `submit`, `dry-run`, `exception`.

Loglarda **şifre yoktur**; yalnızca proxy kullanıcı adı yazılır.
