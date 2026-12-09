# Katkı Rehberi

[English](CONTRIBUTING.md) · [Türkçe](CONTRIBUTING-tr.md)

Katkılar bekleniyor. Yeni bir DNSBL adaptörü eklemek en değerli katkı —
tek dosya, CLI'a dokunmuyorsun.

## En hızlı katkı: yeni sağlayıcı

1. Sağlayıcının kaldırma akışını **elle** incele (geliştirici araçları →
   Network). Hangi alanlar POST ediliyor? Captcha var mı? Referer istiyor mu?
2. [`docs/adding-a-provider.md`](docs/adding-a-provider.md) rehberini izle.
3. Adaptörü yaz, `REGISTRY`'ye ekle.
4. **Test sırasını atlama:** `scan` → dry-run → tek IP ile `--go` → toplu.
5. Bulduğun tuzağı hem adaptörün docstring'ine hem
   [`docs/provider-notes.md`](docs/provider-notes.md) satırına yaz.

## Kurulum

```bash
git clone https://github.com/ipv4-center/blacklist-removal.git
cd blacklist-removal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp data/proxy-creds.example.tsv data/proxy-creds.tsv   # doldur (gitignore'da)
git config core.hooksPath .githooks                    # tek seferlik, commit metadata temiz kalsın
```

`.githooks/prepare-commit-msg`, AI kodlama ajanlarının her commite eklediği
`Co-authored-by: Cursor <…>` satırını siler; yoksa GitHub ikinci bir commit yazarı
gösterir. Ayar repo-yereldir ve commit'lenmez, bu yüzden her klon bu tek satırı
çalıştırmalı.

Bağımlılık yok sayılır: `pip install -e .` kurarsan `blremoval` komutu da
gelir.

## Kurallar

- **Şifre ve gerçek müşteri IP'si commit etme.**
  [`SECURITY.md`](SECURITY.md) içindeki commit öncesi kontrolü çalıştır.
  Örnek veride RFC 5737 aralığını kullan (`203.0.113.0/24`,
  `198.51.100.0/24`, `192.0.2.0/24`).
- **`--go` olmadan test et.** Yeni bir adaptör `self.dry_run` bayrağına
  saygı duymak zorundadır; aksi hâlde prova modu gerçek istek gönderir.
- **Çıkış IP doğrulamasını baypas eden kod ekleme.** Bu kapı, hatalı bir
  proxy havuzunun üçüncü taraf IP'lerini koruyan tek şey.
- **Sağlayıcıya nazik ol.** Gönüllüler talep okuyor. IP başına istek
  limitlerini adaptör içinde sert sınırla, hata durumunda körü körüne
  tekrar deneme.
- **Bağımlılığı düşük tut.** Araç bilinçli olarak Selenium/Playwright
  kullanmıyor; ham CDP yeter. Yeni bağımlılık ekleyeceksen PR'da gerekçelendir.

## PR

Küçük PR'lar tercih edilir. Açıklamada şunları yaz:

- Hangi sağlayıcı / hangi davranış
- Nasıl test edildi (komutlar dahil)
- Yakalanan tuzak varsa ne olduğu

## Soru mu var?

Issue aç. Bir sağlayıcının akışı tersine mühendislikle zor olduysa, o
bilgiyi dokümante etmek tek başına değerli bir PR.
