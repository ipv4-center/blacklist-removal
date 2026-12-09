"""DroneBL (dnsbl.dronebl.org) — tarayıcı gerektiren form adaptörü.

Mekanizma: her kaydın bir incident ID'si var ve kaldırma formu üç
tuzağa sahip. Hepsini aşmadan formu gönderemezsin:

  1. REFERER KONTROLÜ
     `/remove?incident=N` adresine `Page.navigate` ile gitmek Referer
     başlığı TAŞIMAZ ve sunucu reddeder:
         "Nice try, but thats not the way we roll nowadays. (REF)"
     Parantez içindeki kod reddin sebebini söy: REF=referer, SES=session.
     ÇÖZÜM: /lookup sayfasındaki gerçek "request removal" linkine
     gerçek fareyle tıklamak (Chrome doğal referer gönderir).

  2. reCAPTCHA v2 (checkbox)
     Token dışarıdan üretilemez; curl POST'ları hep reddedilir.
     ÇÖZÜM: gerçek Chrome, hedef IP'nin proxy'si üzerinden.
     Deneyim: kaliteli proxy havuzundan checkbox TEK TIKLA geçiyor,
     görsel meydan okuma neredeyse hiç gelmiyor (27/27 gözlem).

  3. KAYIT DURUMU
     Talep alınınca link "pending removal" olur ve TIKANAMAZ.
     Fiilen kalkınca "listing not active" olur. İkisi de "dokunma" demek;
     tekrar denemek gereksiz. `discover()` yalnız tıklanabilir linkleri döner.

Ayrıca: bir IP'nin BİRDEN FAZLA kaydı olabilir ve operatör "tümünü
kaldırman gerekir" der. `discover()` hepsini döner.
"""
from __future__ import annotations

import json
import re
import time

from ..browser import (RECAPTCHA_CHECKBOX_OFFSET, recaptcha_state,
                       wait_recaptcha_token)
from ..config import Proxy, USER_AGENT
from .base import Provider, Result, Task

BASE = "https://www.dronebl.org"
FORM_MARKER = "Manual removal request form"
#: formdaki reCAPTCHA site anahtarı (genel bilgi, sayfada açıkça duruyor)
SITEKEY = "6LeGBBgTAAAAACzoL7xOtpzuDsCn1-s-tzWVde4B"


class DroneblProvider(Provider):
    name = "dronebl"
    zone = "dnsbl.dronebl.org"
    requires_browser = True
    requires_own_exit_ip = True

    # -------------------------------------------------- keşif
    def discover(self, ip: str, proxy: Proxy) -> list[Task]:
        """Lookup sayfasından KALDIRILABİLİR incident'ları listeler.

        'pending removal' ve 'listing not active' satırlarında link
        olmadığı için otomatik elenir.
        """
        from ..net import curl_via
        html = curl_via(proxy.curl_url, f"{BASE}/lookup?ip={ip}", timeout=30)
        return [Task(ip=ip, ref=inc) for inc in self._incidents(html)]

    @staticmethod
    def _incidents(html: str) -> list[str]:
        out = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
            m = re.search(r"/remove\?incident=(\d+)", row)
            if m:
                out.append(m.group(1))
        return out

    def check_state(self, ip: str, proxy: Proxy) -> str:
        from ..net import curl_via
        html = curl_via(proxy.curl_url, f"{BASE}/lookup?ip={ip}", timeout=30)
        if not html:
            return "error"
        if "listing not active" in html:
            return "not active"
        if "pending removal" in html:
            return "pending"
        if "/remove?incident=" in html:
            return "listed"
        if "There are listings for" not in html:
            return "clean"
        return "bilinmeyen"

    # -------------------------------------------------- delist
    def delist_browser(self, task: Task, proxy: Proxy, session) -> Result:
        """session: BrowserSession (köprü + Chrome + CDP tek elde)."""
        cdp = session.cdp
        ip, inc = task.ip, task.ref

        # 1) lookup'a git (sunucu bu IP'yi "görülmuş" işaretler)
        cdp.goto(f"{BASE}/lookup?ip={ip}", settle=2.0)

        # 2) form: MUTLAKA linke tıklayarak git (referer için)
        if not cdp.click_link(f'a[href="/remove?incident={inc}"]'):
            return Result(task, False, "link",
                          "link yok (muhtemelen zaten pending/aktif değil)",
                          str(proxy))
        for _ in range(25):
            if FORM_MARKER in cdp.body_text():
                break
            time.sleep(0.6)

        body = cdp.body_text()
        if FORM_MARKER not in body:
            why = "Nice try (referer/session)" if "Nice try" in body else "form yok"
            return Result(task, False, "form", why, str(proxy))

        # 3) alanları doldur
        filled = session.fill_form({
            "name": self.submitter_name,
            "email": self.submitter_email,
            "notes": self.notes,
        })
        if not filled:
            return Result(task, False, "fill", "form alanları bulunamadı",
                          str(proxy))

        # 4) reCAPTCHA
        state, err = session.solve_recaptcha()
        if err:
            return Result(task, False, "captcha", err, str(proxy))

        if not session.dry_run:
            # 5) gönder
            if not session.click_submit():
                return Result(task, False, "submit", "buton bulunamadı",
                              str(proxy))
            verdict = self._read_verdict(cdp)
            ok = verdict == "kabul"
            return Result(task, ok, "submit", verdict, str(proxy))

        return Result(task, True, "dry-run",
                      f"captcha gecti (token {state['token_len']} kr)",
                      str(proxy))

    @staticmethod
    def _read_verdict(cdp, timeout: float = 25) -> str:
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.8)
            text = cdp.body_text()
            low = text.lower()
            if "has been sent" in low or "dealt with shortly" in low \
                    or "thank you" in low:
                return "kabul"
            if "nice try" in text:
                return "reddedildi (nice try)"
            if "captcha" in low and any(k in low for k in
                                        ("fail", "invalid", "please")):
                m = re.search(r"[^\n]*[Cc]aptcha[^\n]*", text)
                return "captcha reddi: " + (m.group(0).strip()[:70]
                                            if m else "?")
        return "belirsiz"
