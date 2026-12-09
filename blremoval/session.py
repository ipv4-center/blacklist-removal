"""Bir IP için tarayıcı oturumu: köprü + Chrome + CDP + captcha çözümü.

Sağlayıcı adaptörleri (`providers/`) bu nesneyi kullanır; Chrome/CDP
ayrıntıları burada kalır.

MANUEL CAPTCHA DENEYİMİ
    Google görsel meydan okuma açarsa: Chrome öne getirilir ve terminalde
    uyarı basılır. Kullanıcı ENTER'A BASMAZ — token üretildiği anda
    (0.7 sn aralıkla kollar) akış KENDİLİĞİNE devam eder.
"""
from __future__ import annotations

import json
import time

from .browser import (CDP, Chrome, FILL_FORM_JS, RECAPTCHA_CHECKBOX_OFFSET,
                      recaptcha_state, wait_recaptcha_token)
from .config import Proxy
from .net import Bridge, free_port

#: form alanı adı -> CSS seçici üretici
DEFAULT_SELECTOR = "input[name={name}], textarea[name={name}]"


class BrowserSession:
    def __init__(self, proxy: Proxy, debug_port: int | None = None,
                 chrome_bin: str | None = None, dry_run: bool = False,
                 selector: str = DEFAULT_SELECTOR,
                 log=print) -> None:
        self.proxy = proxy
        self.debug_port = debug_port or free_port(19300)
        self.chrome_bin = chrome_bin
        self.dry_run = dry_run
        self.selector = selector
        self.log = log
        self.bridge: Bridge | None = None
        self.chrome: Chrome | None = None
        self.cdp: CDP | None = None

    # -------------------------------------------------- yaşam döngüsü
    def __enter__(self) -> "BrowserSession":
        self.bridge = Bridge(self.proxy, free_port(18800))
        self.bridge.start()
        self.chrome = Chrome(self.bridge, self.debug_port,
                             chrome_bin=self.chrome_bin)
        if not self.chrome.start():
            raise RuntimeError("Chrome başlatılamadı "
                               "(BLREMOVAL_CHROME ile yolu göster)")
        self.cdp = CDP(self.debug_port)
        self.cdp.connect()
        time.sleep(1.5)
        return self

    def __exit__(self, *exc) -> None:
        if self.cdp:
            self.cdp.close()
        if self.chrome:
            self.chrome.stop()
            self.chrome.cleanup()

    # -------------------------------------------------- form
    def fill_form(self, values: dict[str, str]) -> bool:
        """Ad -> değer haritasını forma yazar (React uyumlu native setter)."""
        res = self.cdp.evaljs(
            f"({FILL_FORM_JS})(function(n){{return {json.dumps(self.selector)}"
            ".replace('{name}', n);}}, "
            f"{json.dumps(values)})")
        out = json.loads(res)
        if not out.get("ok"):
            self.log(f"    eksik alan: {out.get('missing')}")
        return bool(out.get("ok"))

    def click_submit(self, name: str = "ok") -> bool:
        pos = self.cdp.evaljs(
            "(function(){var b=document.querySelector('input[name=%s]"
            ",button[name=%s],button[type=submit]');"
            "if(!b) return '';"
            "b.scrollIntoView({block:'center'});"
            "var r=b.getBoundingClientRect();"
            "return JSON.stringify({x:Math.round(r.left+r.width/2),"
            "y:Math.round(r.top+r.height/2)});})()"
            % (json.dumps(name), json.dumps(name)))
        if not pos:
            return False
        p = json.loads(pos)
        self.cdp.human_click(p["x"], p["y"])
        return True

    # -------------------------------------------------- captcha
    def solve_recaptcha(self, auto_timeout: float = 12,
                        manual_timeout: float = 1800,
                        allow_manual: bool = True
                        ) -> tuple[dict | None, str | None]:
        """reCAPTCHA v2 checkbox'u çözer. (state, hata) döner.

        Otomatik geçmezse kullanıcıya sorar ve token'ı sessizce kollar.
        """
        cdp = self.cdp
        state = recaptcha_state(cdp)
        if not state["has_widget"]:
            return None, "reCAPTCHA widget yok"
        if state["token_len"] > 30:
            return state, None

        for attempt in (1, 2):
            rect = state["rect"]
            if not rect:
                time.sleep(1.5)
                state = recaptcha_state(cdp)
                continue
            dx, dy = RECAPTCHA_CHECKBOX_OFFSET
            x, y = rect["x"] + dx, rect["y"] + dy
            self.log(f"    captcha tiklaniyor ({x},{y}) deneme {attempt}")
            cdp.human_click(x, y)
            got = wait_recaptcha_token(cdp, auto_timeout)
            if got:
                return got, None
            state = recaptcha_state(cdp)
            if attempt == 1:
                self.log("    token gelmedi, tekrar deneniyor...")
                time.sleep(1.2)

        if not allow_manual:
            return None, "captcha otomatik gecilmedi (--no-ask)"

        self._ask_manual(state)
        got = wait_recaptcha_token(cdp, manual_timeout)
        if not got:
            return None, f"{int(manual_timeout)} sn icinde token uretilmedi"
        if self.chrome:
            self.chrome.raise_window()
        self.log("    captcha cozuldu, devam ediliyor...")
        return got, None

    def _ask_manual(self, state: dict) -> None:
        bar = "=" * 70
        self.log(f"\n{bar}")
        self.log("  >>> CAPTCHA ELLE COZULMELI")
        if state.get("challenge"):
            self.log("  Google goruntu secme meydan okumasi acti.")
        else:
            self.log("  Checkbox isaretlendi ama Google token uretmedi.")
        self.log("  Chrome penceresi one geldi -> captcayi coz.")
        self.log("  Cozuldugu AN otomatik devam eder (ENTER gerekmez).")
        self.log(bar, )
        if self.chrome:
            self.chrome.raise_window()
