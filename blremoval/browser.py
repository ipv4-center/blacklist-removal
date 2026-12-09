"""Chrome driver: CDP client + proxied browser lifecycle.

Why a real browser? Many delist forms use reCAPTCHA v2 (checkbox). The token
cannot be produced externally; Google checks the consistency of the browser
that minted the token and the IP it comes from. So the form must be filled and
submitted in a real Chrome, through the target IP's proxy.

CDP is raw but dependency-free: the only external package is
`websocket-client`.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

import websocket

from .net import Bridge

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Google Chrome Beta.app/Contents/MacOS/Google Chrome Beta",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium-browser",
    "/usr/bin/chromium",
]


def find_chrome(explicit: str | None = None) -> str:
    """Finds the Chrome executable.

    The `BLREMOVAL_CHROME` environment variable overrides everything.
    """
    for cand in (explicit, os.environ.get("BLREMOVAL_CHROME")):
        if cand and os.path.exists(cand):
            return cand
    for cand in CHROME_CANDIDATES:
        if os.path.exists(cand):
            return cand
    raise FileNotFoundError(
        "Chrome not found. Install it or point BLREMOVAL_CHROME to its path.")


class CDP:
    """Minimal Chrome DevTools Protocol client (single tab)."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.ws = None
        self._id = 0

    def connect(self, url_match: str | None = None) -> dict:
        targets = json.load(urllib.request.urlopen(
            f"http://127.0.0.1:{self.port}/json", timeout=5))
        pages = [t for t in targets if t.get("type") == "page"]
        if url_match:
            pages = [p for p in pages if url_match in (p.get("url") or "")] or pages
        if not pages:
            raise RuntimeError("CDP page target not found")
        self.ws = websocket.create_connection(
            pages[0]["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
        return pages[0]

    def cmd(self, method: str, params: dict | None = None,
            timeout: float = 30) -> dict:
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method,
                                 "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            self.ws.settimeout(max(0.5, end - time.time()))
            try:
                msg = json.loads(self.ws.recv())
            except Exception:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", "cdp error"))
                return msg.get("result", {})
        raise TimeoutError(method)

    def close(self) -> None:
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass

    # -------------------------------------------------- helpers
    def evaljs(self, expression: str, await_promise: bool = False,
               timeout: float = 30):
        r = self.cmd("Runtime.evaluate", {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
        }, timeout=timeout)
        exc = r.get("exceptionDetails")
        if exc:
            raise RuntimeError("js: " + json.dumps(exc)[:300])
        return r.get("result", {}).get("value")

    def body_text(self) -> str:
        """Page text; doesn't blow up while the page is still empty."""
        return self.evaljs("document.body ? document.body.innerText : ''") or ""

    def goto(self, url: str, settle: float = 2.0) -> None:
        self.cmd("Page.enable")
        self.cmd("Page.navigate", {"url": url})
        time.sleep(settle)
        for _ in range(20):
            if self.evaljs("document.readyState") in ("interactive", "complete"):
                break
            time.sleep(0.4)
        time.sleep(0.6)

    def mouse_move(self, x: int, y: int) -> None:
        self.cmd("Input.dispatchMouseEvent", {
            "type": "mouseMoved", "x": x, "y": y, "buttons": 0})

    def click(self, x: int, y: int) -> None:
        for mtype in ("mousePressed", "mouseReleased"):
            self.cmd("Input.dispatchMouseEvent", {
                "type": mtype, "x": x, "y": y, "button": "left",
                "clickCount": 1,
                "buttons": 1 if mtype == "mousePressed" else 0})

    def human_click(self, x: int, y: int) -> None:
        """Approach movement + click, to avoid tripping the reCAPTCHA score."""
        for dx, dy in ((-40, -25), (-18, -10), (0, 0)):
            self.mouse_move(x + dx, y + dy)
            time.sleep(0.06)
        self.click(x, y)
        time.sleep(0.08)

    def click_link(self, css_selector: str) -> bool:
        """Finds the first link with the given CSS selector and really clicks it.

        CRITICAL: going to the form URL with `Page.navigate` does NOT carry a
        `Referer` header. Many forms (DroneBL included) check the referer and
        reject you. Clicking the real link makes the browser send a natural
        referer — lose this and you can't open the form at all.
        """
        pos = self.evaljs(
            "(function(){var a=document.querySelector(%s);"
            "if(!a) return '';"
            "a.scrollIntoView({block:'center'});"
            "var r=a.getBoundingClientRect();"
            "return JSON.stringify({x:Math.round(r.left+r.width/2),"
            "y:Math.round(r.top+r.height/2)});})()"
            % json.dumps(css_selector))
        if not pos:
            return False
        p = json.loads(pos)
        time.sleep(0.4)
        self.human_click(p["x"], p["y"])
        return True

    def wait_for(self, predicate_js: str, timeout: float = 40,
                 every: float = 0.7) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.evaljs(predicate_js):
                    return True
            except Exception:
                pass
            time.sleep(every)
        return False


class Chrome:
    """Chrome behind the bridge proxy, with CDP on and a fresh profile."""

    def __init__(self, bridge: Bridge, debug_port: int,
                 user_data_dir: str | None = None,
                 chrome_bin: str | None = None,
                 window_size: str = "1280,1000") -> None:
        self.bridge = bridge
        self.debug_port = debug_port
        self.dir = user_data_dir or tempfile.mkdtemp(prefix="blremoval_")
        self.chrome_bin = chrome_bin
        self.window_size = window_size
        self.proc = None

    def start(self, url: str = "about:blank", timeout: float = 40) -> bool:
        os.makedirs(self.dir, exist_ok=True)
        self.proc = subprocess.Popen([
            find_chrome(self.chrome_bin),
            f"--user-data-dir={self.dir}",
            f"--proxy-server={self.bridge.endpoint}",
            # the CDP port and local services must NOT go through the proxy
            "--proxy-bypass-list=127.0.0.1;localhost",
            f"--remote-debugging-port={self.debug_port}",
            "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--disable-sync",
            "--disable-component-update", "--disable-features=Translate",
            f"--window-size={self.window_size}",
            url,
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        end = time.time() + timeout
        while time.time() < end:
            try:
                json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{self.debug_port}/json/version",
                    timeout=2))
                return True
            except Exception:
                time.sleep(0.5)
        return False

    def stop(self) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None

    def cleanup(self) -> None:
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def raise_window(self) -> None:
        """Brings the window to the front (if the user will solve a captcha)."""
        if not sys_platform_is_mac():
            return
        subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to set frontmost of '
             '(first process whose name is "Google Chrome") to true'],
            capture_output=True)


def sys_platform_is_mac() -> bool:
    import platform
    return platform.system() == "Darwin"


# ------------------------------------------------------------ form JS
FILL_FORM_JS = """
function fillForm(sel, values) {
  var set = function (el, v) {
    var proto = el.constructor.prototype;
    var desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && desc.set) { desc.set.call(el, v); } else { el.value = v; }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  };
  var missing = [];
  Object.keys(values).forEach(function (name) {
    var el = document.querySelector(sel(name));
    if (!el) { missing.push(name); return; }
    set(el, values[name]);
  });
  return JSON.stringify({ok: missing.length === 0, missing: missing});
}
"""

RECAPTCHA_STATE_JS = """
(function () {
  var w = document.querySelector('.g-recaptcha');
  var f = w ? w.querySelector('iframe') : null;
  var r = f ? f.getBoundingClientRect() : null;
  var ta = document.getElementById('g-recaptcha-response');
  var t = ta ? ta.value : '';
  if (!t && window.grecaptcha) { try { t = grecaptcha.getResponse(0) || ''; } catch (e) {} }
  var challenge = null;
  try {
    var ifr = document.querySelectorAll(
      'iframe[title*="challenge"], iframe[src*="bframe"]');
    if (ifr.length) {
      var q = ifr[ifr.length - 1].getBoundingClientRect();
      challenge = {x: Math.round(q.left), y: Math.round(q.top),
                   w: Math.round(q.width), h: Math.round(q.height)};
    }
  } catch (e) {}
  return JSON.stringify({
    rect: r ? {x: Math.round(r.left), y: Math.round(r.top),
               w: Math.round(r.width), h: Math.round(r.height)} : null,
    token_len: t.length, challenge: challenge, has_widget: !!w
  });
})()
"""

# reCAPTCHA v2 standard widget: centre of the checkbox in the 304x78 iframe
RECAPTCHA_CHECKBOX_OFFSET = (26, 26)


def recaptcha_state(cdp: CDP) -> dict:
    return json.loads(cdp.evaljs(RECAPTCHA_STATE_JS))


def wait_recaptcha_token(cdp: CDP, timeout: float) -> dict | None:
    """Polls until a token is produced; returns None on timeout."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            state = recaptcha_state(cdp)
            if state["token_len"] > 30:
                return state
        except Exception:
            pass
        time.sleep(0.7)
    return None
