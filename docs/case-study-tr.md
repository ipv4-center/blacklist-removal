# Vaka Çalışması — 256 IP'lik Bir /24 Bloğunun Temizliği

[English](case-study.md) · [Türkçe](case-study-tr.md)

> Tüm IP'ler, AS numaraları, alan adları ve kişi bilgileri **anonymize
> edilmiştir.** IP adresleri RFC 5737 dokümantasyon aralığına
> (`203.0.113.0/24`) değiştirilmiştir. Süreç ve sayılar gerçektir.

## Başlangıç durumu

Bir proxy hizmet bloğu: **256 IP** (`203.0.113.0/24`).

Tarama sonucu:

| Sağlayıcı | Listeli | Sebep |
|---|---|---|
| `all.s5h.net` | **68** | spam kaynağı (`127.0.0.2`) |
| `dnsbl.dronebl.org` | **26** | open HTTP proxy (15) · brute force (10) · botnet crawler (3) |
| Toplam benzersiz IP | **75** | 19 IP her iki listede |

Kök neden: alt ağ daha önce **başka bir operatöre kiralanmıştı.** Kiralama
sona ermiş, blok devralınmış ama listeler **önceki kullanıcıdan miras**
kalmıştı. DroneBL kayıtlarının yorumlarında eski hizmetin portları
doğrudan yazıyordu:

```
203.0.113.73  →  "Open HTTP proxy exit IP. Entry at 203.0.113.73:8080"
203.0.113.76  →  "Open HTTP proxy. Endpoint 203.0.113.76:8080"
```

Ayrıca 75 IP'nin **hiçbirinde rDNS (PTR) kaydı yoktu** — her iki listede de
olumsuz sinyal.

## Kritik ders: önce sorunu kapat, sonra delist et

DroneBL'nin kendi politikası: *"if the abuse is still detectable, the
listing returns after any delisting."*

Yani delist'i **önce** yapmak işi boşa harcamak olurdu. Sıra:

```
1. 8080'deki auth'suz HTTP proxy'yi kapat / auth zorunlu kıl   ← HER ŞEYDEN ÖNCE
2. rDNS (PTR) kayıtlarını ekle
3. 24-48 saat temiz trafik tut
4. s5h delist        ← proxy düzeltmesinden bağımsız, hemen yapılabilir
5. DroneBL delist    ← mutlaka proxy düzeltmesinden sonra
```

s5h spam-trap tabanlıdır, proxy tespitine dayanmaz; bu yüzden 4. adım 1'den
bağımsız. DroneBL ise doğrudan proxy davranışını raporluyor.

## Proxy havuzu

Her IP için **ayrı çıkış IP'si** veren, kimlik doğrulamalı HTTP CONNECT
proxy havuzu kullanıldı: 75 IP → 75 proxy kimliği, tek gateway.

```bash
python -m blremoval init-creds --from panel-tablosu.tsv --gateway <gateway>
python -m blremoval verify --all --out data/ips.txt
```

`verify` çıktısı havuzun **mükemmel olmadığını** gösterdi:

```
[1/75] 203.0.113.3    TUTMUYOR  gorunen: timeout/ulasilamadi
[2/75] 203.0.113.4    OK
...
=== OZET ===  dogru=74  bozuk=1
```

Bir port tamamen ölüydü. Doğrulama olmasaydı o IP'ye istek sessizce
gitmeyecek ve "başarılı" loglanacaktı. **Bu, çıkış IP doğrulama kapısının
var olma sebebi.**

## s5h — 68 IP, ~20 dakika, anında

```bash
python -m blremoval delist --provider s5h --ips data/s5h.txt --go --sleep 15
python -m blremoval recheck --provider s5h --ips data/s5h.txt
```

Her IP için: çıkış IP doğrula → **tek** HTTP isteği → bitti. Etki anında
(zone TTL'i 5 sn). Operatör günde 3+ isteği yeniden bloklanma sebebi
saydığı için tekrar deneme yok.

Sonuç: **68/68 temiz.**

## DroneBL — 26 IP / 27 kayıt, 3 tuzağı aşmak

### Deneme 1 — curl ile form POST (BAŞARISIZ)

28 kaydın **28'i de** reddedildi:

```
Nice try, but thats not the way we roll nowadays. (REF)
```

İki sebep:
1. `Referer` başlığı yoktu
2. reCAPTCHA token'ı yoktu (tarayıcıdan çalınan token'ı curl ile göndermek
   de işe yaramıyor — Google token'ı üreten tarayıcı ile gelen IP'yi
   eşleştiriyor)

### Deneme 2 — gerçek Chrome (BAŞARILI)

İki kritik düzeltme:

**1. Linke tıklamak, navigate etmemek.** `Page.navigate` referer taşımaz;
lookup sayfasındaki gerçek `request removal` linkine fareyle tıklamak
Chrome'un doğal referer göndermesini sağlar.

**2. Formu gerçekten tarayıcıda doldurmak.** reCAPTCHA v2 checkbox'una
insan hareketi taklidiyle tıklamak.

Sonuç beklenenden kolaydı: **27 denemenin 27'sinde de görsel meydan okuma
çıkmadı**, checkbox tek tıkla geçti. Kaliteli proxy havuzu, Google'ın güven
eşiğinin üzerindeydi.

```
[3/26] 203.0.113.73
  cikis IP dogrulandi: 203.0.113.73
  1 kayit: 10196236
    form dolduruldu (notes 263 karakter)
    captcha tiklaniyor (51,738) deneme 2
    token alindi (2404 karakter)
    >>> GONDERILDI
```

### Doğru sonuç okuma

İlk bakışta "0 kayıt bulundu" satırı hata gibi görünüyor ama **başarı**
anlamına geliyordu: talep alınınca link `pending removal` oluyor ve
tıkanamıyor hale geliyor. Kayıt fiilen kalkınca `listing not active` oluyor.

İki doğrulama katmanı birlikte okundu:

| Katman | Komut | Sonuç |
|---|---|---|
| Sağlayıcının arayüzü | `check_state()` | 15 IP `not active`, 13 IP `pending` |
| Canlı DNS | `recheck` | Onay geldikçe düşüyor |

**Bekleyen kayıt: 0.**

## Talep metni

İlk denemede uzun (2700 karakter) bir beyan metni kullanıldı. Sonra kısa
metne geçildi (263 karakter) ve **ikisi de kabul edildi.** Gönüllüler için
belirleyici olan uzunluk değil: kimsin, sebep ne, neyi düzelttin.

```
Hi,

The subnet was used (leased) before by another ISP company. The lease is
terminated and the subnet is now announced under a different AS, so we
would like to remove all previous blacklist records.
```

> Not: İlk iki kayıt uzun metinle gitmişti; geri alınamaz. Metni
> çalıştırmadan önce kesinleştirmek gerekiyor — `--go` öncesi tek IP ile
> prova bunu engellerdi.

## Çıkarılan dersler

1. **Çıkış IP doğrulaması opsiyonel değil.** Ölü/kaymış proxy, sessiz
   yanlış sonuç üretir.
2. **`Referer` taşımayan gezinme, referer isteyen formu açamaz.** Parantez
   içindeki hata kodu (REF/SES) doğrudan sebebi söyler — oku.
3. **reCAPTCHA, kaliteli proxy ile tek tıklık; ucuz proxy ile savaş.**
4. **"Kayıt bulunamadı" her zaman hata değildir**; çoğu zaman önceki talebin
   kabul edildiğinin kanıtıdır. Sağlayıcının durum arayüzü ile ayır.
5. **Delist kalıcı değil.** İhlal devam ederse kayıt geri gelir. Önce
   auth'lu proxy, sonra delist.
6. **Dry-run varsayılan olmalı.** Geri alınamayan 250 talep, bir selector
   hatasına ucuza satılmaz.

## Sonraki izleme

```bash
# gönüllü onayı geldikçe DNS kayıtları düşer
python -m blremoval recheck --ips data/ips.txt --watch 3600
```

1 hafta sonra hâlâ `pending` kalan olursa operatörün gönüllü ekibine kibar,
İngilizce bir takip mesajı. Kaba veya tekrarlı mesajlar yanıtsız bırakılıyor.

---

*Bu çalıştırma [IPv4Center](https://ipv4center.com/) tarafından yapıldı.
Blokların için aynı hizmete mi ihtiyacın var?
[IP Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring) ·
ücretsiz sorgu: [IPv4 Blacklist Check](https://ipv4center.com/ip-blacklist-check).*
