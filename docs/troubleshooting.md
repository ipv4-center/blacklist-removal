# Troubleshooting

[English](troubleshooting.md) · [Türkçe](troubleshooting-tr.md)

## Installation / general

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: websocket` | Dependency not installed | `pip install -r requirements.txt` |
| `Chrome bulunamadı` / `Chrome not found` | Chrome not installed / different path | Install it or `export BLREMOVAL_CHROME="/path/Google Chrome"` |
| `proxy gateway adresi bilinmiyor` | No gateway defined in the TSV | Add a `# gateway: host` line to the file or pass `--gateway host` |
| `proxy kimlik dosyası yok` | `data/proxy-creds.tsv` doesn't exist yet | `python -m blremoval init-creds --from <table>` |
| `bilinmeyen sağlayıcı` | Typo | Look at the `choices` list in the `--help` output |

---

## Proxy / exit IP

### `MISMATCH  seen: timeout/unreachable`

The proxy port is dead or the provider has blocked your IP.

```bash
# try a single proxy raw
python - <<'PY'
from blremoval.config import load_pool
from blremoval.net import curl_via
pool = load_pool("data/proxy-creds.tsv")
p = pool.get("203.0.113.10")
print(repr(curl_via(p.curl_url, "https://api.ipify.org", timeout=15))[:200])
PY
```

- Empty/timeout → the port is dead. Ask the provider for a new port.
- **A different IP returned?** Your pool mapping is wrong: don't try to delist
  that IP, remove it from the list.

> Verification is capped at ~40s total (so a dead proxy can't burn 150+ seconds
> with 3 endpoints × retries). On a very slow pool you can pass
> `verify_exit(..., budget=90)`.

### `verify` is very slow

Parallelism defaults to 8:

```bash
python -m blremoval verify --all --workers 20
```

### Chrome opens but the page is blank / proxy error

`--proxy-bypass-list` may have been broken. If the CDP port goes through the
proxy, the browser becomes uncontrollable. Don't remove the
`--proxy-bypass-list=127.0.0.1;localhost` line in `blremoval/browser.py`.

### Chrome opened multiple windows / didn't quit

An interrupt with Ctrl-C can leave process remnants:

```bash
pkill -f "remote-debugging-port=19"
rm -rf /var/folders/*/*/T/blremoval_*        # macOS temp profiles
```

---

## Delist

### `Nice try, but thats not the way we roll nowadays.`

DroneBL rejection. **Read the code in parentheses:**

| Code | Reason | Fix |
|---|---|---|
| `(REF)` | No `Referer` | Go to the link by **clicking** it (`click_link`), not with `navigate` |
| `(SES)` | No session/cookie | Open the `/lookup?ip=` page first |

Details: [provider-notes.md](provider-notes.md)

### `link yok (muhtemelen zaten pending/aktif değil)`

This is **most often a success.** If the "Remove" column in the lookup table is
`pending removal` or `listing not active`, there is no link; it's already
removed or queued. Tell the cases apart:

```bash
python - <<'PY'
from blremoval.config import load_pool
from blremoval.providers import get
pool = load_pool("data/proxy-creds.tsv")
p = get("dronebl")
print(p.check_state("203.0.113.70", pool.get("203.0.113.70")))
# 'not active' -> removed | 'pending' -> queued | 'listed' -> try again
PY
```

### `captcha otomatik gecilmedi (--no-ask)`

If `--no-ask` is off, the tool brings Chrome to the front and polls for the
token for 30 minutes — **no ENTER needed**, it continues the moment you solve
the captcha.

If you keep getting manual captchas, your proxy pool is below Google's trust
threshold. Fix: cleaner (residential) exit IPs, raise `--sleep` (6 → 15s), run
one Chrome at a time.

### `submit: belirsiz`

The response text is unfamiliar. See the real response:

```bash
python -m blremoval delist --provider dronebl --ips data/ips.txt \
       --only 203.0.113.10 --go
# the first 120 characters of the page text are logged to the terminal
```

You can also inspect the result from `data/logs/*.csv`.

### A request was sent despite dry-run

This is a **bug.** The adapter skipped its `self.dry_run` check. Add it to the
top of the relevant `delist_http` / `delist_browser` function:

```python
if self.dry_run:
    return Result(task, True, "dry-run", "not sent", str(proxy))
```

### `recheck` still shows listed but the provider says "removed"

There are two separate truths:

| Check | What it tells you |
|---|---|
| `recheck` (DNS) | Whether the zone still publishes the IP |
| `check_state()` (web) | Your record's state in the operator's UI |

On DroneBL, once a request is accepted the UI says `pending` but **DNS is still
listed**; it drops after approval (1 day – 1 week). This is expected behaviour.

Conversely, on s5h the effect is instant: `recheck --provider s5h` shows the
result immediately.

### `recheck` never changes

Some resolvers cache negative answers aggressively. Verify with a different
resolver:

```bash
dig +short 115.113.0.203.dnsbl.dronebl.org @1.1.1.1
dig +short 115.113.0.203.all.s5h.net @8.8.8.8
```

---

## Security notes

- `data/proxy-creds.tsv` is **never committed** (`.gitignore` covers it, mode
  `600`). If you committed it by accident: `git rm --cached` is **not enough**,
  rewrite history and **rotate** the passwords.
- Logs contain only the proxy username; no password is ever written.
- Exit IP verification sends only your IP information to third-party endpoints.
  If you need more privacy, use your own `whatismyip` server with one line in
  `config.py`.
