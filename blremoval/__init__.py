"""blremoval — DNSBL delist ve doğrulama araç seti.

Sağlayıcıdan bağımsız çekirdek (proxy havuzu, DNS doğrulama, tarayıcı
sürücüsü) + sağlayıcı başına ince adaptörler (`providers/`).

Herkesin kendi proxy'sinden çıkması gereken bir problem olduğu için tüm
akış "IP -> proxy" eşlemesi üzerine kuruludur.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
