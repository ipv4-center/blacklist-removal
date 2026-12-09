# blremoval — DNSBL Delist & Verification Tool

[English](README.md) · [Türkçe](README-tr.md)

**Maintained by [IPv4Center](https://ipv4center.com/)** — the IPv4 blacklist
removal tooling built by the team behind the
[IPv4 Center](https://ipv4center.com/) platform.

An open-source command-line tool that **automatically removes blacklist
(DNSBL) records** for an IP block and runs a **live DNS verification** after
each removal.

What makes it different: **every IP is represented through its own proxy.**

Many delist mechanisms require that "the request comes from the listed IP
itself." Others (reCAPTCHA-protected forms) check the IP the token was issued
to. So cleaning a 250-IP block means you need 250 distinct exit IPs and an
automation that **never mixes them up**. This tool was written for exactly
that job.

```
IP list ──> proxy pool ──> exit IP verification ──> delist ──> DNS verify
 (scan)      (init-creds)      (verify / REQUIRED)    (delist)     (recheck)
```

---

## Prefer not to do it yourself?

If you would rather not run the automation, IPv4Center offers this as a
managed service and a free tool:

| | |
|---|---|
| **[IP Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring)** | Managed service — we watch your ranges and handle the removals for you. |
| **[Free IPv4 Blacklist Check](https://ipv4center.com/ip-blacklist-check)** | Free online tool — check any IP against the major blacklists in seconds, no signup. |

Questions? **[info@ipv4center.com](mailto:info@ipv4center.com)**

---

## Features

| | |
|---|---|
| **Proxy pool requirement** | Each IP exits through its own proxy; a non-matching IP is **skipped automatically** |
| **Exit IP verification** | A gate before every delist: "does this proxy really exit as this IP?" |
| **Browser automation** | Real Chrome + CDP for reCAPTCHA v2 forms (dependency-free, raw protocol) |
| **Manual captcha handoff** | If Google shows a challenge, the browser comes to the front; the moment you solve it, it **continues automatically** |
| **Dry-run by default** | The default mode **never sends** anything by accident |
| **Two delist modes** | HTTP (seconds, instant effect) and browser (form + captcha) |
| **Pluggable providers** | Adding a new DNSBL = one file, no CLI changes |
| **Dependencies** | A single package: `websocket-client` |

---

## Installation

```bash
git clone https://github.com/ipv4-center/blacklist-removal.git
cd blacklist-removal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
git config core.hooksPath .githooks   # optional: strips AI-agent co-author trailers
```

Chrome is required (for browser-based providers). It is found automatically on
macOS/Linux; if it lives elsewhere:

```bash
export BLREMOVAL_CHROME="/path/to/Google Chrome"
```

---

## Quick start

### 1. Build the proxy list ⚠️ REQUIRED STEP

The proxy pool is the **foundation** of the whole delist system. Without
proxies you cannot remove a single IP — and a wrong proxy means trying to
clean the wrong IP.

Use the table you copy from your proxy provider's dashboard directly:

```
Port    Exit IP       Username           Password       Proxy String
14821   203.0.113.1   pool_user_a1b2c3   secret1111     pool_user_a1b2c3:secret1111@proxy.example.net:14821
14822   203.0.113.2   pool_user_d4e5f6   secret2222     pool_user_d4e5f6:secret2222@proxy.example.net:14822
```

```bash
python -m blremoval init-creds --from provider-table.tsv \
                               --gateway proxy.example.net
# -> data/proxy-creds.tsv  (chmod 600, in .gitignore)
```

Column names and their order vary between providers; if there is a
"Proxy String" column in `user:pass@gw:port` form, the rest is unnecessary. To
fill it in by hand: [`data/proxy-creds.example.tsv`](data/proxy-creds.example.tsv).

> **Security:** `data/proxy-creds.tsv` contains credentials. Do not commit it,
> share it, or log it. `.gitignore` covers it; the file mode is set to `600`.

### 2. Verify the proxies

Check whether every proxy in the pool **really exits as its own IP**. Dead
ports and shifted mappings surface here:

```bash
python -m blremoval verify --all
python -m blremoval verify --all --out data/ips.txt   # write only the good ones
```

```
[1/75] 203.0.113.1    MISMATCH  seen: timeout/unreachable
[2/75] 203.0.113.2    OK
```

### 3. Find listed IPs (no proxy needed)

```bash
python -m blremoval scan --ips data/my-block.txt \
                         --listed-out data/ips.txt --out data/scan.csv
```

```
LISTED 203.0.113.115     s5h=127.0.0.2, dronebl=127.0.0.13
=== SUMMARY ===  listed=75  clean=181
```

### 4. Delist — rehearse first, then go live

```bash
# REHEARSAL: nothing is sent, only the routes are tested
python -m blremoval delist --provider s5h --ips data/ips.txt

# REAL
python -m blremoval delist --provider s5h --ips data/ips.txt --go
```

### 5. Verify

```bash
python -m blremoval recheck --ips data/ips.txt
python -m blremoval recheck --ips data/ips.txt --watch 300   # every 5 min
```

---

## Commands

| Command | What it does | Proxy required? |
|---|---|---|
| `init-creds` | Builds the credentials file from a provider table | — |
| `verify` | Confirms each proxy exits as its own IP | Yes |
| `scan` | Queries IPs against DNSBL zones | **No** |
| `delist` | Sends removal requests (default: dry-run) | Yes |
| `recheck` | Live DNS check after delisting | **No** |

`--help` for every command:

```bash
python -m blremoval delist --help
```

---

## Providers

| Provider | Zone | Mode | Effect time |
|---|---|---|---|
| `s5h` | `all.s5h.net` | HTTP (no browser) | **instant** |
| `dronebl` | `dnsbl.dronebl.org` | Browser + reCAPTCHA | volunteer approval, ~1 day–1 week |

Adding a new list takes one file: [`docs/adding-a-provider.md`](docs/adding-a-provider.md)

---

## Why is the proxy pool so critical?

This is the **single, non-negotiable rule** the tool enforces:

> You can only represent an IP by exiting **through that IP's own proxy.**

There are two bad outcomes from breaking it:

1. **You try to clean the wrong IP.** Operators treat this as abuse and block
   your entire pool.
2. **The request is rejected.** Self-service lists like s5h require the request
   to originate from the listed IP itself; forms like DroneBL's compare the
   reCAPTCHA token's IP against the target.

The tool guarantees this **in code**:

```
for each IP:
  1. is a proxy in the pool?           no -> SKIP
  2. does the proxy really exit
     as that IP? (external endpoint)   no -> SKIP   <- an unskippable gate
  3. only then send the request
```

In practice part of your pool will be **dead or shifted** (real observation: in
a 75-proxy pool, one port was entirely dead). That is why `verify` must run
before delisting; `delist` performs the same check on its own anyway.

**Choosing a proxy pool:**
- It must give a **separate exit IP per address** (shared/rotating proxies
  won't work).
- It must support HTTP CONNECT + `Proxy-Authorization`.
- High-quality/clean IPs let you pass a captcha with one click; cheap
  datacenter pools trigger visual challenges.

---

## Security principles

- **Credentials are never embedded in source code.** The single source is `data/proxy-creds.tsv` (in `.gitignore`, mode `600`).
- **Dry-run by default.** No command sends a removal request to a provider without `--go`.
- **Per-IP request limits.** Some operators treat more than 3 requests per day as a reason to re-list; the `s5h` adapter sends **exactly 1** request per IP.
- **No passwords in logs.** Logs only ever contain the proxy username.
- **No data leaks to third parties.** Exit IP verification only talks to public endpoints that echo your IP back. Swap in your own `whatismyip` server with one line in [`blremoval/config.py`](blremoval/config.py).

---

## Documentation

| Document | Contents |
|---|---|
| [docs/how-it-works.md](docs/how-it-works.md) | Delist mechanisms, the technical reason proxies are mandatory, captcha behaviour |
| [docs/provider-notes.md](docs/provider-notes.md) | Per-provider traps: referer checks, `Nice try` codes, record states |
| [docs/adding-a-provider.md](docs/adding-a-provider.md) | Guide to writing a new DNSBL adapter |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Error tables and fixes |
| [docs/case-study.md](docs/case-study.md) | The real cleanup of a 75-IP /24 block (anonymized) |
| [SECURITY.md](SECURITY.md) | Sensitive data scope, pre-commit checks, leak recovery |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution rules, new-provider PR flow |

Turkish versions of every document live alongside them with a `-tr` suffix
(e.g. [`README-tr.md`](README-tr.md), [`docs/how-it-works-tr.md`](docs/how-it-works-tr.md)).

---

## About IPv4Center

**blremoval** is developed by [IPv4Center](https://ipv4center.com/) — IPv4
address trading, leasing and blacklist infrastructure.

- **[IPv4 Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring)** — managed listing/delisting monitoring for your ranges
- **[Free IPv4 Blacklist Check](https://ipv4center.com/ip-blacklist-check)** — instant multi-RBL lookup, free, no account
- **[info@ipv4center.com](mailto:info@ipv4center.com)** — contact

---

## Disclaimer

This tool sends removal requests only for IP blocks you **own or are
authorised to manage.** Request texts are read by human volunteers at the
operator. Sending requests for IPs you are not authorised to manage is an
attempt to delete someone else's security record — don't.

---

## License

[MIT](LICENSE)

Copyright © [IPv4Center](https://ipv4center.com/)
