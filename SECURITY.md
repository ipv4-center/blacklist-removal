# Security Policy

[English](SECURITY.md) · [Türkçe](SECURITY-tr.md)

## Sensitive data scope

Information that must **never** be in this repository:

| Data | Where it lives | Why |
|---|---|---|
| Proxy username / password | `data/proxy-creds.tsv` (**gitignored**, mode `600`) | Access credentials |
| Customer IP lists | `data/*.txt`, `data/*.csv` (gitignored) | Customer privacy |
| Run logs | `data/logs/` (gitignored) | Contains IPs + usernames |
| API keys | environment variable or OS keychain | — |

Shared example files are **always** converted to the RFC 5737 documentation
ranges (`203.0.113.0/24`, `198.51.100.0/24`, `192.0.2.0/24`) and fictional
usernames.

## Pre-commit check

```bash
# If this command prints anything, STOP — there is a password/IP leak
git diff --cached | grep -inE "password|passwd|secret|:..*@.*:[0-9]{4,5}"

# Are the files that should be tracked actually tracked?
git ls-files data/
```

The expected `git ls-files data/` output is **only**:

```
data/ips.example.txt
data/notes.example.txt
data/proxy-creds.example.tsv
```

If any other file is listed, cancel the commit.

## If you commit by accident

`git rm --cached <file>` is **not enough** — the file stays in history, and if
it was pushed, everyone can access it.

```bash
# 1) Rotate the passwords immediately (the most critical step)
# 2) Rewrite history
git filter-repo --invert-paths --path data/proxy-creds.tsv --force
# 3) Force push (everyone must re-clone after a force push)
git push --force --all origin
git push --force --tags origin
```

Once a repository has been public, treat those credentials as **revoked**.

## Security features in the code

- **Credentials are never embedded in source code**; the TSV file is the only
  source.
- **`Proxy.__str__` hides the password** — it cannot be printed to logs by
  accident.
- **Exit IP verification is mandatory**; no request is sent for a non-matching
  IP, so a broken pool cannot affect third-party IPs.
- **Dry-run by default**; no removal request is sent without `--go`.
- **Request limits are hard-coded inside the adapter** (e.g. s5h: 1 request per
  IP).

## Reporting a vulnerability

Do not open a public issue if you found a vulnerability. Reach the repository
owners via **GitHub private vulnerability reporting**:
*Security → Report a vulnerability*.

You can also write to **[info@ipv4center.com](mailto:info@ipv4center.com)** —
please use English; a Turkish report is fine too.
