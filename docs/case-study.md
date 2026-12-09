# Case Study — Cleaning a 256-IP /24 Block

[English](case-study.md) · [Türkçe](case-study-tr.md)

> All IPs, AS numbers, domain names and personal details are **anonymized.**
> IP addresses were replaced with the RFC 5737 documentation range
> (`203.0.113.0/24`). The process and the numbers are real.

## Starting situation

A proxy service block: **256 IPs** (`203.0.113.0/24`).

Scan result:

| Provider | Listed | Reason |
|---|---|---|
| `all.s5h.net` | **68** | spam source (`127.0.0.2`) |
| `dnsbl.dronebl.org` | **26** | open HTTP proxy (15) · brute force (10) · botnet crawler (3) |
| Total unique IPs | **75** | 19 IPs on both lists |

Root cause: the subnet had previously been **leased to another operator.** The
lease ended, the block was taken over, but the lists were **inherited from the
previous user.** The comments on the DroneBL records named the old service's
ports directly:

```
203.0.113.73  →  "Open HTTP proxy exit IP. Entry at 203.0.113.73:8080"
203.0.113.76  →  "Open HTTP proxy. Endpoint 203.0.113.76:8080"
```

Also, **none** of the 75 IPs had an rDNS (PTR) record — a negative signal on
both lists.

## The critical lesson: close the problem first, delist second

DroneBL's own policy: *"if the abuse is still detectable, the listing returns
after any delisting."*

So delisting **first** would have wasted the work. The order:

```
1. Close the unauthenticated HTTP proxy on 8080 / require auth   ← BEFORE EVERYTHING
2. Add rDNS (PTR) records
3. Keep 24-48 hours of clean traffic
4. s5h delist        ← independent of the proxy fix, can be done immediately
5. DroneBL delist    ← strictly after the proxy fix
```

s5h is spam-trap based and doesn't rely on proxy detection, so step 4 is
independent of step 1. DroneBL reports proxy behaviour directly.

## The proxy pool

An authenticated HTTP CONNECT proxy pool giving a **separate exit IP per
address** was used: 75 IPs → 75 proxy identities, one gateway.

```bash
python -m blremoval init-creds --from panel-table.tsv --gateway <gateway>
python -m blremoval verify --all --out data/ips.txt
```

The `verify` output showed the pool was **not perfect**:

```
[1/75] 203.0.113.3    MISMATCH  seen: timeout/unreachable
[2/75] 203.0.113.4    OK
...
=== SUMMARY ===  good=74  broken=1
```

One port was entirely dead. Without verification, no request would ever have
reached that IP and it would have been logged as "successful." **This is exactly
why the exit IP verification gate exists.**

## s5h — 68 IPs, ~20 minutes, instant

```bash
python -m blremoval delist --provider s5h --ips data/s5h.txt --go --sleep 15
python -m blremoval recheck --provider s5h --ips data/s5h.txt
```

Per IP: verify exit IP → **one** HTTP request → done. The effect is instant
(zone TTL is 5s). No retries, because the operator counts 3+ requests per day as
a reason to re-list.

Result: **68/68 clean.**

## DroneBL — 26 IPs / 27 records, getting past 3 traps

### Attempt 1 — form POST with curl (FAILED)

**All 28** of the 28 records were rejected:

```
Nice try, but thats not the way we roll nowadays. (REF)
```

Two reasons:
1. There was no `Referer` header
2. There was no reCAPTCHA token (sending a token stolen from the browser via
   curl doesn't work either — Google matches the browser that minted the token
   against the originating IP)

### Attempt 2 — real Chrome (SUCCESS)

Two critical fixes:

**1. Click the link, don't navigate.** `Page.navigate` carries no referer;
clicking the real `request removal` link on the lookup page with the mouse makes
Chrome send a natural referer.

**2. Actually fill the form in the browser.** Click the reCAPTCHA v2 checkbox
with simulated human movement.

The result was easier than expected: **no visual challenge in any of the 27
attempts**, the checkbox passed with a single click. The quality proxy pool was
above Google's trust threshold.

```
[3/26] 203.0.113.73
  exit IP verified: 203.0.113.73
  1 record: 10196236
  form filled (notes 263 characters)
  clicking captcha (51,738) attempt 2
  token received (2404 characters)
  >>> SUBMITTED
```

### Reading the result correctly

At first glance a "0 records found" line looks like an error, but it **meant
success**: once a request is accepted, the link becomes `pending removal` and
can no longer be clicked. When the record is actually gone it becomes
`listing not active`.

Both verification layers were read together:

| Layer | Command | Result |
|---|---|---|
| Provider's UI | `check_state()` | 15 IPs `not active`, 13 IPs `pending` |
| Live DNS | `recheck` | drops as approvals arrive |

**Records still waiting: 0.**

## The request text

The first attempt used a long (2700 character) statement. Then a short text was
used (263 characters) and **both were accepted.** What matters to volunteers
isn't length: who you are, what the cause was, what you fixed.

```
Hi,

The subnet was used (leased) before by another ISP company. The lease is
terminated and the subnet is now announced under a different AS, so we
would like to remove all previous blacklist records.
```

> Note: the first two records had gone out with the long text; that can't be
> undone. Finalising the text before running it is required — rehearsing with a
> single IP before `--go` would have prevented this.

## Lessons learned

1. **Exit IP verification is not optional.** A dead/shifted proxy silently
   produces a wrong result.
2. **Navigation that carries no `Referer` cannot open a form that wants one.**
   The error code in parentheses (REF/SES) states the reason directly — read it.
3. **reCAPTCHA is one click with a quality proxy; a war with a cheap proxy.**
4. **"No records found" isn't always an error**; most of the time it's proof
   your earlier request was accepted. Separate the cases with the provider's
   state UI.
5. **Delisting isn't permanent.** If the abuse continues, the record comes back.
   Authenticated proxies first, delist second.
6. **Dry-run must be the default.** 250 irreversible requests shouldn't be
   gambled away on a selector bug.

## Ongoing monitoring

```bash
# DNS records drop as volunteer approvals arrive
python -m blremoval recheck --ips data/ips.txt --watch 3600
```

If anything is still `pending` after a week, a polite English follow-up message
to the operator's volunteer team. Rude or repeated messages are left unanswered.

---

*Built and run by [IPv4Center](https://ipv4center.com/). Need this done for your
ranges? [IP Blacklist Monitoring](https://ipv4center.com/ip-blacklist-monitoring)
· free lookup: [IPv4 Blacklist Check](https://ipv4center.com/ip-blacklist-check).*
