# Per-Provider Traps

[English](provider-notes.md) · [Türkçe](provider-notes-tr.md)

Every DNSBL operator has different rough edges in its removal flow. This
document collects the behaviours found **by experimenting** while writing the
adapters — so you don't hit the same wall twice.

---

## DroneBL (`dnsbl.dronebl.org`)

Requires a browser. It has three separate traps; miss one and you can't submit
the form at all.

### Trap 1 — Referer check

Navigating to `/remove?incident=N` with `Page.navigate` does **not** carry a
`Referer` header. The server rejects you:

```
Nice try, but thats not the way we roll nowadays. (REF)
```

**The code in parentheses tells you why you were rejected** — reading it is the
shortest path to a fix:

| Code | Reason | Fix |
|---|---|---|
| `(REF)` | Referer header missing/wrong | Go to the link by **clicking** it |
| `(SES)` | No session/cookie | Open the `/lookup?ip=` page first |

**Fix:** click the real `request removal` link on the `/lookup` page with a
real mouse click. Chrome then sends a natural referer.

```python
# WRONG — carries no referer
cdp.cmd("Page.navigate", {"url": f"{BASE}/remove?incident={inc}"})

# RIGHT
cdp.goto(f"{BASE}/lookup?ip={ip}")
cdp.click_link(f'a[href="/remove?incident={inc}"]')
```

If you're testing with `curl`, the order must be: first `/lookup?ip=` (cookie +
"this IP was seen" marker), then `/remove?incident=` + `-e <lookup url>`.

### Trap 2 — reCAPTCHA v2

The form has a `.g-recaptcha` widget; the token cannot be produced externally.

Tried and **failed** approaches:
- `curl POST` without a token → `Nice try`
- Sending a token stolen from the browser via curl → Google matches the
  fingerprint of the browser that minted the token against the originating IP;
  rejected

**Fix:** fill in and submit the form in real Chrome, through the target IP's
proxy.

### Trap 3 — Reading the record state

The "Remove" column of the lookup table has three states. **Don't touch two of
them:**

| Column value | Meaning | What to do |
|---|---|---|
| `request removal` (link) | Awaiting removal | **Send the request** |
| `pending removal` (plain text) | Your request was received, awaiting a volunteer | **Don't touch** (there is no link anyway) |
| `listing not active` (plain text) | The record is effectively gone | **Don't touch** |

Because `discover()` only returns rows containing a link, an IP that looks like
"0 records" at first glance is actually **successful.** Don't mistake that for
an error; separate the cases with `check_state()`:

```bash
# A "no record / pending" line usually means SUCCESS.
# To be sure, ask the provider for its own state:
python - <<'PY'
from blremoval.config import load_pool
from blremoval.providers import get
pool = load_pool("data/proxy-creds.tsv")
p = get("dronebl")
for ip in ["203.0.113.70", "203.0.113.111"]:
    print(ip, p.check_state(ip, pool.get(ip)))
PY
```

### IPs with multiple records

An IP can have **more than one** incident record (different date/class). The
operator says "you must remove all of them" — if one remains, the IP stays
listed. `discover()` returns all of them and the tool submits them in order.

### Effect time

After a request is accepted, volunteer review typically takes **1 day – 1 week**.
The DNS record drops only after that approval; `recheck` will keep seeing the IP
as listed until then. That is not a bug.

### Result message matching

An accepted request returns these phrases: `has been sent`,
`dealt with shortly`, `thank you`. The tool looks for them; if none appear it
logs the result as `unclear` and does **not** count it as a success.

---

## s5h.net (`all.s5h.net`)

The easiest provider. One HTTP request, instant effect, no browser.

```
GET http://www.usenix.org.uk/content/rblremove     <- from the listed IP
```

### Trap — request limit

The operator treats **more than 3 removal requests per day** as a reason to
re-list. That is why the adapter sends **exactly 1** request per IP and does
**not retry** on errors.

Keep the gap reasonable in bulk runs with `--sleep` (default 6s).

### Exit IP proof

The operator's own `whatismyip` page returns an `IPv4: <address>` header. The
adapter reads that header **before** the delist and compares it to the target;
on a mismatch it moves on without sending anything for that IP.

### Verification

The zone TTL is very short (seconds). `recheck` shows the result immediately:

```bash
python -m blremoval recheck --provider s5h --ips data/ips.txt
```

---

## General: writing the request text (notes)

Most operators have a free-text field in the form and volunteers read it. Common
reasons for rejection:

- Long generic templates that look copy-pasted
- Not answering "why can't you use this IP?"
- **Hiding** that you are a service provider — DroneBL explicitly says "state it"
- Not saying how you fixed the problem (if it isn't fixed, the record comes back)

A good text is 3–5 sentences: **who you are → the cause → what you fixed → what
you want.**

Template and example: [`data/notes.example.txt`](../data/notes.example.txt)

### Preventing re-listing

Delisting is **not permanent on its own.** If operators keep seeing active
abuse, they put the record back (DroneBL's records don't expire by themselves).

Before delisting:
- Make proxies **authentication-required** (this is the real fix for an "open
  proxy" accusation on its own)
- Close the source of the abuse (close the reported port / add auth)
- Add **rDNS (PTR)** if possible — many lists don't have it, it's a trust signal
- Keep 24–48 hours of clean traffic, **then** send the delist request

---

## Checklist when adding your own provider

1. Verify the DNS zone: `dig +short <reversed-ip>.<zone>` → should return `127.0.0.x`
2. Is removal **self-service or human-approved?** → `requires_browser`
3. Must the request come from the target IP? → `requires_own_exit_ip` (usually yes)
4. Does the form check `Referer`? → if so, **click the link**, don't navigate
5. Is there a captcha? what kind? → use `session.solve_recaptcha()`
6. Can you distinguish record states? → so `discover()` filters the noise
7. Is there a request limit? → hard-code it in the adapter
8. **Respect the `self.dry_run` flag** (otherwise rehearsal mode is a lie)

Details: [adding-a-provider.md](adding-a-provider.md)
