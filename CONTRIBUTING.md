# Contributing

[English](CONTRIBUTING.md) · [Türkçe](CONTRIBUTING-tr.md)

Contributions are welcome. Adding a new DNSBL adapter is the most valuable
contribution — one file, no changes to the CLI.

## The fastest contribution: a new provider

1. Inspect the provider's removal flow **by hand** (developer tools →
   Network). Which fields are POSTed? Is there a captcha? Does it require a
   Referer?
2. Follow [`docs/adding-a-provider.md`](docs/adding-a-provider.md).
3. Write the adapter, add it to `REGISTRY`.
4. **Do not skip the test order:** `scan` → dry-run → `--go` on a single IP →
   bulk.
5. Document any trap you find in both the adapter's docstring and a line in
   [`docs/provider-notes.md`](docs/provider-notes.md).

## Setup

```bash
git clone https://github.com/ipv4-center/blacklist-removal.git
cd blacklist-removal
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp data/proxy-creds.example.tsv data/proxy-creds.tsv   # fill in (gitignored)
git config core.hooksPath .githooks                    # one-off, keeps commit metadata clean
```

`.githooks/prepare-commit-msg` strips the `Co-authored-by: Cursor <…>` trailer that
AI coding agents append to every commit they run, which otherwise shows up on
GitHub as a second commit author. The setting is repository-local and is not
committed, so each clone needs the one line above.

The dependency is optional: `pip install -e .` also installs a `blremoval`
command.

## Documentation language

English is the **default language** for everything in this repository. If you
want to add or refresh a Turkish translation, edit the matching `-tr.md` file
(for example `docs/how-it-works-tr.md`) and keep the English file as the
source of truth.

## Rules

- **Never commit passwords or real customer IPs.** Run the pre-commit check in
  [`SECURITY.md`](SECURITY.md). Use the RFC 5737 ranges for example data
  (`203.0.113.0/24`, `198.51.100.0/24`, `192.0.2.0/24`).
- **Test without `--go`.** A new adapter must respect the `self.dry_run` flag;
  otherwise rehearsal mode would send real requests.
- **Never add code that bypasses exit IP verification.** That gate is the only
  thing protecting third-party IPs from a broken proxy pool.
- **Be polite to the provider.** Volunteers read the requests. Hard-code
  per-IP request limits inside the adapter and don't blindly retry on errors.
- **Keep dependencies low.** The tool deliberately avoids Selenium/Playwright;
  raw CDP is enough. If you must add a dependency, justify it in the PR.

## Pull requests

Small PRs are preferred. In the description, include:

- Which provider / which behaviour
- How it was tested (including the commands)
- Any trap you caught, and what it was

## Questions?

Open an issue. If reverse-engineering a provider's flow was hard, documenting
that knowledge is a valuable PR on its own. For anything that shouldn't be
discussed publicly, write to **[info@ipv4center.com](mailto:info@ipv4center.com)**.
