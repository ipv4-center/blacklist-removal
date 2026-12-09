# Sağlayıcı Bazında Tuzaklar

[English](provider-notes.md) · [Türkçe](provider-notes-tr.md)

Her DNSBL operatörünün kaldırma akışında farklı pürüzler var. Bu belge,
adaptörleri yazarken **deneyerek** bulunan davranışları toplar — aynı
duvara ikinci kez çarpmaman için.

---

## DroneBL (`dnsbl.dronebl.org`)

Tarayıcı gerektirir. Üç ayrı tuzağı var; birini kaçırırsan formu hiç
gönderemezsin.

### Tuzak 1 — Referer kontrolü

`/remove?incident=N` adresine `Page.navigate` ile gitmek `Referer` başlığı
**TAŞIMAZ**. Sunucu reddeder:

```
Nice try, but thats not the way we roll nowadays. (REF)
```

**Parantez içindeki kod reddin sebebini söy** — bunu okumak hata ayıklamanın
en kısa yolu:

| Kod | Sebep | Çözüm |
|---|---|---|
| `(REF)` | Referer başlığı yok/yanlış | Linke **tıklayarak** git |
| `(SES)` | Oturum/çerez yok | Önce `/lookup?ip=` sayfasını aç |

**Çözüm:** `/lookup` sayfasındaki gerçek `request removal` linkine gerçek
fareyle tıklamak. Chrome o zaman doğal referer gönderir.

```python
# YANLIŞ — referer taşımaz
cdp.cmd("Page.navigate", {"url": f"{BASE}/remove?incident={inc}"})

# DOĞRU
cdp.goto(f"{BASE}/lookup?ip={ip}")
cdp.click_link(f'a[href="/remove?incident={inc}"]')
```

Ayrıca `curl` ile deniyorsan sıra şu olmalı: önce `/lookup?ip=` (çerez +
"bu IP görüldü" işareti), sonra `/remove?incident=` + `-e <lookup url>`.

### Tuzak 2 — reCAPTCHA v2

Formda `.g-recaptcha` widget'ı var; token dışarıdan üretilemez.

Denenmiş ve **işe yaramayan** yollar:
- Token'sız `curl POST` → `Nice try`
- Tarayıcıdan çaldığın token'ı curl ile göndermek → Google, token'ı üreten
  tarayıcının parmak izi ile geldiği IP'yi eşleştirir; reddedilir

**Çözüm:** formu gerçekten Chrome'da, hedef IP'nin proxy'si üzerinden
doldurup göndermek.

### Tuzak 3 — Kayıt durumunu okumak

Lookup tablosunun "Remove" sütunu üç hâlde. **İkisinde dokunma:**

| Sütun değeri | Anlamı | Ne yapmalı |
|---|---|---|
| `request removal` (link) | Kaldırma bekliyor | **Talep gönder** |
| `pending removal` (düz yazı) | Talebin alındı, gönüllü bekliyor | **Dokunma** (link zaten yok) |
| `listing not active` (düz yazı) | Kayıt fiilen kalkmış | **Dokunma** |

`discover()` yalnızca link içeren satırları döndürdüğü için ilk bakışta
"0 kayıt" görünen IP aslında **başarılı** demektir. Bunu hata sanma;
`check_state()` ile ayır:

```bash
# 'kayit yok/pending' satırı genelde BAŞARI demektir.
# Emin olmak için sağlayıcının kendi durumunu sor:
python - <<'PY'
from blremoval.config import load_pool
from blremoval.providers import get
pool = load_pool("data/proxy-creds.tsv")
p = get("dronebl")
for ip in ["203.0.113.70", "203.0.113.111"]:
    print(ip, p.check_state(ip, pool.get(ip)))
PY
```

### Çok kayıtlı IP'ler

Bir IP'nin **birden fazla** incident kaydı olabilir (farklı tarih/sınıf).
Operatör "tümünü kaldırman gerekir" der — biri kalırsa IP listeli kalır.
`discover()` hepsini döner ve araç sırayla gönderir.

### Etki süresi

Talep alındıktan sonra gönüllü incelemesi tipik **1 gün – 1 hafta**.
DNS kaydı bu onaydan sonra düşer; `recheck` o zamana kadar listeli görmeye
devam eder. Bu bir hata değil.

### Sonuç mesajı eşleştirmesi

Kabul edilen talep şu ifadeleri döndürür: `has been sent`,
`dealt with shortly`, `thank you`. Araç bunları arar; hiçbiri yoksa sonucu
`belirsiz` diye loglar ve **başarılı saymaz**.

---

## s5h.net (`all.s5h.net`)

En kolay sağlayıcı. Tek HTTP isteği, anında etki, tarayıcı gerekmez.

```
GET http://www.usenix.org.uk/content/rblremove     <- listelenmiş IP'den
```

### Tuzak — istek limiti

Operatör, **günde 3'ten fazla** kaldırma isteğini yeniden bloklanma sebebi
sayıyor. Bu yüzden adaptör IP başına **tam 1** istek atar ve hata durumunda
**tekrar denemez.**

Toplu çalıştırmada `--sleep` ile arayı makul tut (varsayılan 6 sn).

### Çıkış IP kanıtı

Operatörün kendi `whatismyip` sayfası `IPv4: <adres>` başlığı döndürür.
Adaptör delist'ten **önce** bu başlığı okur ve hedefle karşılaştırır;
eşleşmezse IP'ye istek atmadan geçer.

### Doğrulama

Zone TTL'i çok kısa (saniyeler). `recheck` sonucu hemen gösterir:

```bash
python -m blremoval recheck --provider s5h --ips data/ips.txt
```

---

## Genel: talep metni (notes) yazarken

Operatörlerin çoğunda formda serbest metin alanı var ve gönüllüler bunu
okuyor. Reddedilen taleplerin ortak sebepleri:

- Jenerik / kopyala-yapıştır izlenimi veren uzun şablonlar
- "Neden bu IP'yi kullanamıyorsun?" sorusunu cevaplamamak
- Hizmet sağlayıcı olduğunu **gizlemek** — DroneBL açıkça "beyan et" der
- Sorunu nasıl çözdüğünü söylememek (çözülmemişse kayıt geri gelir)

İyi bir metin 3–5 cümle: **kimsin → sebep → neyi düzelttin → ne istiyorsun.**

Şablon ve örnek: [`data/notes.example.txt`](../data/notes.example.txt)

### Tekrar listelenmeyi önlemek

Delist **tek başına kalıcı değil.** Operatörler aktif ihlal görmeye devam
ederse kaydı geri koyar (DroneBL'nin kayıtları kendiliğinden düşmüyor).

Delist'ten önce:
- Proxy'leri **kimlik doğrulamalı** yap (tek başına "open proxy" suçlamasının
  gerçek çözümü bu)
- İhlalin kaynağını kapat (raporlanan portu kapat / auth ekle)
- Mümkünse **rDNS (PTR)** ekle — birçok listede yok, güven sinyali
- 24–48 saat temiz trafik tut, **sonra** delist iste

---

## Kendi sağlayıcını eklerken kontrol listesi

1. DNS zone'unu doğrula: `dig +short <ters-ip>.<zone>` → `127.0.0.x` gelmeli
2. Kaldırma **self-service mı, insan onaylı mı?** → `requires_browser`
3. Talep hedef IP'den mi gelmeli? → `requires_own_exit_ip` (genelde evet)
4. Form `Referer` kontrol ediyor mu? → ediyorsa **linke tıkla**, navigate etme
5. Captcha var mı? türü ne? → `session.solve_recaptcha()` kullan
6. Kayıt durumunu ayırt edebiliyor musun? → `discover()` gürültüyü elesin
7. İstek limiti var mı? → adaptörde sert sınırla
8. **`self.dry_run` bayrağına saygı duy** (aksi hâlde prova modu yalan olur)

Detay: [adding-a-provider.md](adding-a-provider.md)
