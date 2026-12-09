# Güvenlik Politikası

[English](SECURITY.md) · [Türkçe](SECURITY-tr.md)

## Hassas veri kapsamı

Bu depoda **bulunmaması gereken** bilgiler:

| Veri | Nerede tutulur | Neden |
|---|---|---|
| Proxy kullanıcı adı / şifresi | `data/proxy-creds.tsv` (**gitignore'da**, mod `600`) | Erişim kimliği |
| Müşteri IP listeleri | `data/*.txt`, `data/*.csv` (gitignore'da) | Müşteri gizliliği |
| Çalıştırma logları | `data/logs/` (gitignore'da) | IP + kullanıcı adı içerir |
| API anahtarları | ortam değişkeni veya işletim sistemi anahtar deposu | — |

Paylaşılan örnek dosyalar **her zaman RFC 5737 dokümantasyon aralığına**
(`203.0.113.0/24`, `198.51.100.0/24`, `192.0.2.0/24`) ve uydurma
kullanıcı adlarına dönüştürülür.

## Commit öncesi kontrol

```bash
# Bu komut çıktı verirse DUR — şifre/IP sızıntısı var
git diff --cached | grep -inE "password|passwd|secret|:..*@.*:[0-9]{4,5}"

# İzlenmesi gerekenler gerçekten izleniyor mu?
git ls-files data/
```

Beklenen `git ls-files data/` çıktısı **yalnızca** şunlardır:

```
data/ips.example.txt
data/notes.example.txt
data/proxy-creds.example.tsv
```

Başka bir dosya listeleniyorsa commit'i iptal et.

## Yanlışlıkla commit edersen

`git rm --cached <dosya>` **yetmez** — dosya geçmişte kalır ve push
edildiyse herkes erişebilir.

```bash
# 1) Şifreleri hemen değiştir (en kritik adım)
# 2) Geçmişi temizle
git filter-repo --invert-paths --path data/proxy-creds.tsv --force
# 3) Zorunlu push (güçlü itme sonrası herkes yeniden klonlamalı)
git push --force --all origin
git push --force --tags origin
```

Depo bir kez public olduysa o kimlik bilgilerini **geçersiz say.**

## Kod tarafı güvenlik özellikleri

- **Kimlik bilgileri kaynak koda gömülmez**; tek kaynak TSV dosyasıdır.
- **`Proxy.__str__` şifreyi gizler** — loglara yanlışlıkla basılamaz.
- **Çıkış IP doğrulama zorunludur**; eşleşmeyen IP'ye istek gitmez, bu
  yüzden hatalı bir havuz üçüncü taraf IP'leri etkilemez.
- **Varsayılan dry-run**; `--go` olmadan kaldırma isteği gönderilmez.
- **İstek limitleri** adaptör içinde sert sınırlıdır (ör. s5h: IP başına 1).

## Raporlama

Güvenlik açığı bulduysan public issue açma; depo sahiplerine **GitHub
özel güvenlik tavsiyesi (Private vulnerability reporting)** üzerinden
ulaş: *Security → Report a vulnerability*.

Ayrıca **[info@ipv4center.com](mailto:info@ipv4center.com)** adresine de
yazabilirsin.
