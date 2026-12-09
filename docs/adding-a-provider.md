# Adding a New Provider (DNSBL)

[English](adding-a-provider.md) · [Türkçe](adding-a-provider-tr.md)

Supporting a new blacklist takes **one file**. You don't touch the CLI, the
runner, or the browser layer.

---

## 0. Explore first

Before writing any code, inspect the provider's removal flow **by hand**:

```bash
# 1) Is the zone right? (example IP 203.0.113.115)
dig +short 115.113.0.203.<zone>

# 2) What does the removal page want? (form fields, captcha, referer)
#    Open the "Network" tab in your browser's developer tools and complete
#    the removal flow by hand; note the POSTed fields.

# 3) Must the request come from the target IP?
#    Usually yes. To be sure, try with a proxy that isn't your IP; if it's
#    rejected, it's mandatory.
```

The answers to these 5 questions determine the adapter's skeleton:

| Question | What it decides |
|---|---|
| Is a browser required (captcha/JS)? | `requires_browser` |
| Must the request come from the target IP? | `requires_own_exit_ip` |
| Per record or per IP? | contents of `discover()` |
| How many removable units are there? | multiple records in `discover()` |
| Is there a request limit? | hard limit in the adapter |

---

## 1. Create the file

`blremoval/providers/example.py`:

```python
"""Example DNSBL (dnsbl.example.com) — <requires a browser or not>.

Mechanism: <the operator's removal flow in 2-3 sentences>

My trap:
  <write the rough edge you found; the next reader will be you>
"""
from __future__ import annotations

from ..config import Proxy
from .base import Provider, Result, Task


class ExampleProvider(Provider):
    name = "example"
    zone = "dnsbl.example.com"
    requires_browser = False        # True if there is a captcha
    requires_own_exit_ip = True

    def discover(self, ip: str, proxy: Proxy) -> list[Task]:
        """Lists the units to be removed for this IP.

        Filter out records that are already queued / already gone HERE;
        otherwise you'll send the same request over and over.
        """
        return [Task(ip=ip)]

    def delist_http(self, task: Task, proxy: Proxy) -> Result:
        if self.dry_run:            # <- DON'T FORGET
            return Result(task, True, "dry-run", "not sent", str(proxy))
        ...
        return Result(task, ok, "delist", detail, str(proxy))
```

## 2. Register it

`blremoval/providers/__init__.py`:

```python
from .example import ExampleProvider

REGISTRY: dict[str, type[Provider]] = {
    DroneblProvider.name: DroneblProvider,
    S5hProvider.name: S5hProvider,
    ExampleProvider.name: ExampleProvider,      # <- that's all
}
```

`--provider example` shows up automatically in `scan`, `delist` and `recheck`.

---

## 3. Which interface will you use?

### HTTP flow (`requires_browser = False`)

```python
from ..net import curl_via

def delist_http(self, task, proxy):
    if self.dry_run:
        return Result(task, True, "dry-run", "not sent", str(proxy))
    out = curl_via(proxy.curl_url, self.DELIST_URL, timeout=25)
    ok = "removed" in out.lower()
    return Result(task, ok, "delist", out[:120], str(proxy))
```

### Browser flow (`requires_browser = True`)

The `session` object bundles bridge + Chrome + CDP in one place:

```python
def delist_browser(self, task, proxy, session):
    cdp = session.cdp

    cdp.goto(f"{BASE}/lookup?ip={task.ip}")

    # WHERE A REFERER IS REQUIRED, USE click_link, NOT navigate
    if not cdp.click_link(f'a[href="/remove?id={task.ref}"]'):
        return Result(task, False, "link", "no link", str(proxy))

    if not session.fill_form({"name": self.submitter_name,
                              "email": self.submitter_email,
                              "notes": self.notes}):
        return Result(task, False, "fill", "no field", str(proxy))

    state, err = session.solve_recaptcha()      # captcha + manual handoff
    if err:
        return Result(task, False, "captcha", err, str(proxy))

    if session.dry_run:
        return Result(task, True, "dry-run", f"token {state['token_len']}", str(proxy))

    session.click_submit()
    return Result(task, "thank" in cdp.body_text().lower(),
                  "submit", cdp.body_text()[:120], str(proxy))
```

`session` API:

| Method | What it does |
|---|---|
| `session.cdp` | Raw CDP client (`goto`, `evaljs`, `body_text`, `human_click`, `click_link`, `wait_for`) |
| `session.fill_form({name: value})` | Fills with the native setter (React-compatible) |
| `session.solve_recaptcha()` | reCAPTCHA v2; asks the user if it isn't passed automatically |
| `session.click_submit()` | `input[name=ok]` / `button[type=submit]` |
| `session.dry_run` | Rehearsal mode flag |

If the form field names differ from the default, override `DEFAULT_SELECTOR`:

```python
session.selector = "form#x input[name={name}], form#x textarea[name={name}]"
```

---

## 4. Test order

**Never test with a real submission straight away.**

```bash
# 1) zone verification
python -m blremoval scan --provider example --ips data/ips.txt

# 2) discovery: which units does it find? (nothing is sent if this is wrong)
python -m blremoval delist --provider example --ips data/ips.txt --only 203.0.113.10

# 3) end-to-end dry-run (captcha included, no submit)
python -m blremoval delist --provider example --ips data/ips.txt --only 203.0.113.10

# 4) real submission for a SINGLE IP, verify the result by hand
python -m blremoval delist --provider example --ips data/ips.txt --only 203.0.113.10 --go

# 5) only then, bulk
python -m blremoval delist --provider example --ips data/ips.txt --go
```

---

## Common mistakes

| Mistake | Consequence | Correct approach |
|---|---|---|
| Not checking `self.dry_run` | Rehearsal mode **sends real requests** | Check it at the top of every `delist_*` function |
| Going to the form with `Page.navigate` | `Nice try` / referer rejection | `session.cdp.click_link(...)` |
| Making `discover()` always return 1 record | IPs with multiple records stay partially listed | Actually parse the source |
| Re-sending for a record that is already `pending` | The operator counts it as spam | Filter it inside `discover()` |
| Retrying on errors | You exceed the request limit | Hard-code the limit in the adapter |
| Writing the password to the log | Credential leak | Use `Result(..., str(proxy))` — `__str__` hides the password |
| Setting `Result.ok` from HTTP 200 | A rejected page also returns 200 | Look for the acceptance phrase in the response **text** |
