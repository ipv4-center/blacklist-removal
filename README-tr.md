# blremoval — DNSBL Delist & Doğrulama Aracı

[English](README.md) · [Türkçe](README-tr.md)

**[IPv4Center](https://ipv4center.com/) tarafından geliştirilmiştir** — IPv4
blacklist kaldırma araçları, IPv4 Center platformunun arkasındaki ekip
tarafından yazılmıştır.

Bir IP bloğunun **blacklist (DNSBL) kayıtlarını otomatik kaldıran** ve
kaldırma sonrası **canlı DNS doğrulaması** yapan komut satırı aracı.

Farkı şu: **her IP, kendi proxy'sinden çıkarak temsil edilir.**

Birçok delist mekanizması "talep, listelenmiş IP'nin kendisinden gelsin"
şartı koşar. Bazıları da (reCAPTCHA'lı formlar) token'ın geldiği IP'yi
kontrol eder. Yani 250 IP'lik bir bloğu temizlemek için 250 ayrı çıkış
IP'sine ve bunu **karıştırmayan** bir otomasyona ihtiyacın var. Bu araç o
iş için yazıldı.

```
IP listesi ──> proxy havuzu ──> çıkış IP doğrulama ──> delist ──> DNS doğrulama
 (scan)        (init-creds)        (verify / ZORUNLU)    (delist)     (recheck)
```

---

## Kendin yapmak istemiyor musun?

Otomasyonu çalıştırmak istemezsen IPv4Center bunu hem yönetilen hizmet hem de
ücretsiz araç olarak sunuyor:

| | |
|---|---|
| **[IP Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring)** | Ücretli hizmet — bloklarını bizim adımıza izler, kaldırma taleplerini yönetir. |
| **[Ücretsiz IPv4 Blacklist Kontrolü](https://ipv4center.com/ip-blacklist-check)** | Ücretsiz online araç — herhangi bir IP'yi saniyeler içinde ana blacklist'lere karşı kontrol et, üyelik gerekmez. |

Soruların için: **[info@ipv4center.com](mailto:info@ipv4center.com)**

---

## Özellikler

| | |
|---|---|
| **Proxy havuzu zorunluluğu** | Her IP kendi proxy'sinden çıkar; eşleşmeyen IP **otomatik atlanır** |
| **Çıkış IP doğrulama** | Delist'ten önce "bu proxy gerçekten bu IP'den mi çıkıyor?" kapısı |
| **Tarayıcı otomasyonu** | reCAPTCHA v2 formları için gerçek Chrome + CDP (bağımlılıksız, ham protokol) |
| **Manuel captcha devri** | Google meydan okuma açarsa tarayıcı öne gelir; çözdüğün an **otomatik devam eder** |
| **Kuruluk testi** | Varsayılan mod **dry-run** — yanlışlıkla istek gönderemezsin |
| **İki delist modu** | HTTP (saniyeler, anında etki) ve tarayıcı (form + captcha) |
| **Sağlayıcı takılabilirliği** | Yeni DNSBL eklemek = tek dosya, CLI'a dokunmazsın |
| **Bağımlılık** | Tek paket: `websocket-client` |

---

## Kurulum

```bash
git clone https://github.com/ipv4-center/blacklist-removal.git
cd blacklist-removal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
git config core.hooksPath .githooks   # opsiyonel: AI ajanı co-author satırını siler
```

Chrome gerekir (tarayıcı tabanlı sağlayıcılar için). macOS/Linux'ta
otomatik bulunur; farklı bir yoldaysa:

```bash
export BLREMOVAL_CHROME="/yol/Google Chrome"
```

---

## Hızlı başlangıç

### 1. Proxy listesini oluştur ⚠️ ZORUNLU ADIM

Delist sisteminin **temeli proxy havuzudur.** Proxy olmadan hiçbir IP'yi
kaldıramazsın — ve yanlış proxy, yanlış IP'yi temizlemeye çalışmak
demektir.

Proxy sağlayıcının panelinden kopyaladığın tabloyu doğrudan kullan:

```
Port    Çıkış IP      Kullanıcı          Şifre          Proxy String
14821   203.0.113.1   pool_user_a1b2c3   secret1111     pool_user_a1b2c3:secret1111@proxy.example.net:14821
14822   203.0.113.2   pool_user_d4e5f6   secret2222     pool_user_d4e5f6:secret2222@proxy.example.net:14822
```

```bash
python -m blremoval init-creds --from panel-tablosu.tsv \
                               --gateway proxy.example.net
# -> data/proxy-creds.tsv  (chmod 600, .gitignore'da)
```

Kolon adları ve sırası sağlayıcıdan sağlayıcıya değişir; `user:pass@gw:port`
biçimindeki "Proxy String" kolonu varsa gerisi gerekmez. Elle doldurmak
için: [`data/proxy-creds.example.tsv`](data/proxy-creds.example.tsv).

> **Güvenlik:** `data/proxy-creds.tsv` kimlik içerir. Commit etme,
> paylaşma, loglama. `.gitignore` kapsıyor; dosya modu `600` yapılır.

### 2. Proxy'leri doğrula

Havuzdaki her proxy'nin **gerçekten kendi IP'sinden** çıkıp çıkmadığını
kontrol et. Ölü portlar ve kaymış eşleşmeler burada ortaya çıkar:

```bash
python -m blremoval verify --all
python -m blremoval verify --all --out data/ips.txt   # sadece doğruları yaz
```

```
[1/75] 203.0.113.1    TUTMUYOR  gorunen: timeout/ulasilamadi
[2/75] 203.0.113.2    OK
```

### 3. Listeli IP'leri bul (proxy gerekmez)

```bash
python -m blremoval scan --ips data/tum-ip-bloğu.txt \
                         --listed-out data/ips.txt --out data/scan.csv
```

```
LISTELI 203.0.113.115   s5h=127.0.0.2, dronebl=127.0.0.13
=== OZET ===  listeli=75  temiz=181
```

### 4. Delist — önce prova, sonra gerçek

```bash
# PROVA: hiçbir şey gönderilmez, sadece yollar test edilir
python -m blremoval delist --provider s5h --ips data/ips.txt

# GERÇEK
python -m blremoval delist --provider s5h --ips data/ips.txt --go
```

### 5. Doğrula

```bash
python -m blremoval recheck --ips data/ips.txt
python -m blremoval recheck --ips data/ips.txt --watch 300   # 5 dk'da bir
```

---

## Komutlar

| Komut | Ne yapar | Proxy gerekir? |
|---|---|---|
| `init-creds` | Sağlayıcı tablosundan kimlik dosyası üretir | — |
| `verify` | Her proxy'nin kendi IP'sinden çıktığını doğrular | Evet |
| `scan` | IP'leri DNSBL zone'larında sorgular | **Hayır** |
| `delist` | Kaldırma talebi gönderir (varsayılan: dry-run) | Evet |
| `recheck` | Delist sonrası canlı DNS kontrolü | **Hayır** |

Tüm komutlar için `--help`:

```bash
python -m blremoval delist --help
```

---

## Sağlayıcılar

| Sağlayıcı | Zone | Mod | Etki süresi |
|---|---|---|---|
| `s5h` | `all.s5h.net` | HTTP (tarayıcısız) | **anında** |
| `dronebl` | `dnsbl.dronebl.org` | Tarayıcı + reCAPTCHA | gönüllü onayı, ~1 gün–1 hafta |

Yeni bir liste eklemek tek dosya: [`docs/adding-a-provider.md`](docs/adding-a-provider.md)

---

## Proxy havuzu neden bu kadar kritik?

Bu, aracın kabul ettiği **tek ama değişmez kural**:

> Bir IP'yi ancak **o IP'nin kendi proxy'sinden** çıkarak temsil edebilirsin.

Bunu ihlal etmenin iki kötü sonucu var:

1. **Yanlış IP'yi temizlemeye çalışırsın.** Operatörler bunu suistimal
   sayar ve tüm havuzu bloklar.
2. **Talep reddedilir.** s5h gibi self-service listeler talebin bizzat
   listelenmiş IP'den gelmesini şart koşar; DroneBL gibi formlar
   reCAPTCHA token'ının IP'sini hedefle karşılaştırır.

Araç bunu **kodla** garanti eder:

```
her IP için:
  1. proxy havuzda var mı?          yoksa ATLA
  2. proxy gerçekten o IP'den mi
     çıkıyor? (harici uç noktayla)   değilse ATLA   ← atlanamaz bir kapı
  3. sonra ve ancak sonra istek gönder
```

Pratikte havuzun bir kısmı **ölü veya kaymış çıkar** (gerçek gözlem: 75
proxy'lik bir havuzda portlardan biri tamamen ölüydü). `verify` komutu bu
yüzden delist'ten önce çalıştırılmalıdır; `delist` de zaten aynı kontrolü
kendi başına yapar.

**Proxy seçerken:**
- IP başına **ayrı çıkış IP'si** veren bir havuz olmalı (paylaşımlı
  rotasyonlu proxy'lerle çalışmaz).
- HTTP CONNECT + `Proxy-Authorization` desteklemeli.
- Kaliteli/temiz IP'ler captcha'yı tek tıkla geçmeni sağlar; ucuz
  datacenter havuzları görsel meydan okuma üretir.

---

## Güvenlik ilkeleri

- **Kimlik bilgileri kaynak koda asla gömülmez.** Tek kaynak `data/proxy-creds.tsv` (`.gitignore`'da, `600`).
- **Varsayılan dry-run.** `--go` olmayan hiçbir komut sağlayıcıya kaldırma isteği göndermez.
- **IP başına istek limiti.** Bazı operatörler günde 3'ten fazla talebi yeniden bloklanma sebebi sayar; `s5h` adaptörü IP başına **tam 1** istek atar.
- **Loglarda şifre yok.** Loglar yalnızca proxy kullanıcı adını yazar.
- **Üçüncü tarafa veri sızmaz.** Çıkış IP doğrulama yalnızca IP bilgini geri yansıtan genel uç noktalara gider. Kendi `whatismyip` sunucunu [`blremoval/config.py`](blremoval/config.py) içinde tek satırla kendi uç noktanla değiştir.

---

## Dokümantasyon

| Belge | İçerik |
|---|---|
| [docs/how-it-works.md](docs/how-it-works.md) | Delist mekanizmaları, proxy zorunluluğunun teknik gerekçesi, captcha davranışı |
| [docs/provider-notes.md](docs/provider-notes.md) | Sağlayıcı bazında tuzaklar: referer kontrolü, `Nice try` kodları, kayıt durumları |
| [docs/adding-a-provider.md](docs/adding-a-provider.md) | Yeni DNSBL adaptörü yazma rehberi |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Hata tabloları ve çözümleri |
| [docs/case-study.md](docs/case-study.md) | 75 IP'lik bir /24 bloğunun gerçek temizlik süreci (anonymized) |
| [SECURITY.md](SECURITY.md) | Hassas veri kapsamı, commit öncesi kontrol, sızıntı kurtarma |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Katkı kuralları, yeni sağlayıcı PR akışı |

> Bu belgelerin İngilizce asılları `-tr` soneki olmadan duruyor
> (ör. [`README.md`](README.md), [`docs/how-it-works.md`](docs/how-it-works.md)).
> Varsayılan dil İngilizce; Türkçe sürümler ek olarak tutuluyor.

---

## IPv4Center hakkında

**blremoval**, [IPv4Center](https://ipv4center.com/) tarafından geliştirilmiştir
— IPv4 adres alım-satım, kiralama ve blacklist altyapısı.

- **[IPv4 Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring)** — blokların için yönetilen listeleme/delist izleme hizmeti
- **[Ücretsiz IPv4 Blacklist Kontrolü](https://ipv4center.com/ip-blacklist-check)** — anlık çoklu RBL sorgusu, ücretsiz, üyelik yok
- **[info@ipv4center.com](mailto:info@ipv4center.com)** — iletişim

---

## Sorumluluk reddi

Bu araç, **sahibi olduğun veya yönetme yetkin olduğu** IP blokları için
kaldırma talebi gönderir. Talep metinleri operatörün insan gönüllüleri
tarafından okunur. Yetkisiz IP'ler için talep göndermek, başkasının
güvenlik kaydını silmeye çalışmaktır; bunu yapma.

---

## Lisans

[MIT](LICENSE)

Copyright © [IPv4Center](https://ipv4center.com/)
