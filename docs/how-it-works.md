# How It Works

[English](how-it-works.md) · [Türkçe](how-it-works-tr.md)

## 1. DNSBL logic (30 seconds)

A DNSBL is a service that publishes a list of "suspicious IPs" over DNS. The
query is an A record of the reversed IP appended to the zone:

```
IP:     203.0.113.115
Query:  115.113.0.203.dnsbl.dronebl.org  →  A record
```

If you get an answer, the IP is listed. The response code usually carries the
**reason**:

| Response | Meaning |
|---|---|
| `127.0.0.2` | spam source (generic) |
| `127.0.0.13` | brute force / dictionary attack |
| `127.0.0.17` | botnet / crawler |
| `127.0.0.<n>` | zone-specific class code |

The `scan` and `recheck` commands do **exactly this** — DNS queries only, no
HTTP request to any provider, no proxy required.

> **Important:** a DNS answer tells you the *reason for listing*, but it does
> not always reflect *whether the record was actually deleted* (TTL, plus the
> operator's own dashboard state may differ). That is why, after `delist`, both
> `recheck` (DNS) and `provider.check_state()` (the provider's web UI) should
> be read together.

---

## 2. Two different delist mechanisms

### A) Self-service HTTP (example: s5h)

The operator deletes the record instantly from a single HTTP request that must
come **from the listed IP itself**:

```
GET http://<operator>/rblremove        <- must originate from the listed IP
```

Characteristics:
- No browser needed, `curl` is enough
- Effect is **instant**
- **But:** a request from the wrong IP is useless
- **But:** operators punish frequent requests (3+ per day = re-listed). Hence
  **exactly 1 request per IP**, no retries.

Code: [`blremoval/providers/s5h.py`](../blremoval/providers/s5h.py)

### B) Human-approved form + captcha (example: DroneBL)

Every record has an incident ID, and the removal form:

1. performs a **referer check**
2. requires **reCAPTCHA v2**
3. puts the request into **volunteer review** (hours–days)

Characteristics:
- A browser is **mandatory** (the token cannot be produced externally)
- The effect is **not instant**
- The same IP may have **multiple records**; all of them must be removed

Code: [`blremoval/providers/dronebl.py`](../blremoval/providers/dronebl.py)

---

## 3. The proxy pool requirement (the heart of the tool)

Both mechanisms depend on the same condition: **the request must come from the
target IP itself.**

```
a block of 250 IPs  =  250 distinct exit IPs  =  250 proxy identities
```

That is why the flow is built on an "IP → proxy" mapping, and this order is
**fixed**:

```
┌─ IP ──────────────────────────────────────────────────────┐
│ 1. is a proxy in the pool?              no -> SKIP        │
│ 2. does the proxy really exit           no -> SKIP        │
│    as this IP?  (external whatismyip)   <- UNBYPASSABLE   │
│ 3. provider.discover()  → removal units                   │
│ 4. delist (http | browser)                                │
│ 5. log + sleep                                            │
└───────────────────────────────────────────────────────────┘
```

### Why can't step 2 be skipped?

A delist request sent through the wrong proxy means trying to remove **an IP
you do not own.** The consequences:

- The operator treats it as abuse → **your whole pool gets blocked**
- An IP whose record was deleted without its real owner's knowledge gets
  delayed by your request the next time it is listed
- On forms like DroneBL's you are rejected anyway, because the reCAPTCHA
  token's IP does not match the target

### How is exit IP verification done?

`verify_exit()` goes, through the proxy, to public endpoints that echo your IP
back, and compares the returned address to the target:

```python
EXIT_IP_ECHO_URLS = [
    "http://www.usenix.org.uk/content/whatismyip",   # 'IPv4: x.y.z.w' header
    "https://api.ipify.org",
    "https://ifconfig.me/ip",
]
```

The three endpoints are kept as **fallbacks**: if one is under maintenance the
flow shouldn't die. If none is reachable the result is `(False, None)` and the
IP is **skipped** — the tool never delists on a guess.

Using your own endpoint is faster and more private; add your address to the
list in `config.py`:

```python
EXIT_IP_ECHO_URLS = ["https://ip-lookup.yourserver.example/"]
```

### The dead-proxy reality

In a real run, one port of a 75-proxy pool was entirely dead (`timeout`).
Without verification, no request would ever reach that IP and the run would
silently produce a wrong result. That is why `verify` must run before delisting:

```bash
python -m blremoval verify --all --out data/ips.txt
```

---

## 4. Browser automation

Chrome's `--proxy-server` flag does **not accept** a username/password. That is
why a local `Bridge` steps in:

```
Chrome ──> 127.0.0.1:<random port> ──> upstream proxy (Proxy-Authorization added) ──> target
              (Bridge)                     (gateway:port)
```

The bridge carries both plain HTTP and `CONNECT` (HTTPS) tunnels. Chrome is
given `--proxy-bypass-list=127.0.0.1;localhost`; otherwise the CDP port would
also try to go through the proxy and the browser becomes uncontrollable.

The browser is opened with a **fresh profile per IP**: the previous IP's
cookies never leak into the next IP's request. The profile is deleted when the
job is done.

CDP (Chrome DevTools Protocol) is used raw; there is no heavy dependency like
Selenium/Playwright. The only external package is `websocket-client`.

### Filling the form

If `input`/`textarea` values are set directly with `el.value = x`,
framework-based forms (React etc.) won't notice the change. That is why the
native setter is called and then `input` + `change` events are dispatched:

```js
var desc = Object.getOwnPropertyDescriptor(el.constructor.prototype, 'value');
desc.set.call(el, v);
el.dispatchEvent(new Event('input', { bubbles: true }));
```

### reCAPTCHA v2 behaviour

The code clicks the checkbox with **simulated human movement** (approach →
press → release). Experience:

| Observation | Result |
|---|---|
| Quality proxy pool | The checkbox passes with **one click**, no visual challenge at all (27/27) |
| Cheap datacenter pool | Expect a visual challenge → manual handoff |

When a token is produced, the `#g-recaptcha-response` field gets populated. The
tool polls that field every 0.7s.

### Manual captcha handoff

If Google shows a challenge:

1. The Chrome window is **brought to the front** (`osascript` on macOS)
2. A warning is printed to the terminal
3. The user does **not press ENTER** — the moment the token is produced, the
   flow continues **on its own** and submit is clicked
4. The ceiling is 30 minutes; past that the IP is skipped and the next one
   starts

`--no-ask` disables this handoff: if the captcha isn't passed automatically the
IP is skipped (for bulk runs where nobody has to wait).

---

## 5. Why is dry-run the default?

Delist requests are **irreversible**, and operators do not appreciate repeated
requests for the same record. Sending 250 junk requests because of a selector
bug or a wrong IP list makes future requests for that block harder.

That is why no command without `--go` sends a removal request to a provider;
everything is rehearsed except exit IP verification and page loads.

> A bug from the past: in dry-run mode the `s5h` adapter's `delist_http`
> function did not check the flag and sent a real request. `Provider.dry_run`
> now lives in the **base class** and adapters must check it. When writing a new
> adapter, don't forget to respect this flag.

---

## 6. Logging

Every run writes to `data/logs/<provider>-<date>.csv`:

```
timestamp,provider,ip,ref,step,result,proxy_user
2026-12-09 09:31:02 UTC,dronebl,203.0.113.70,10190674,submit,accepted,pool_user_x
```

`step` values: `pool`, `verify`, `discover`, `link`, `form`, `fill`, `captcha`,
`submit`, `dry-run`, `exception`.

Logs contain **no passwords**; only the proxy username is written.
