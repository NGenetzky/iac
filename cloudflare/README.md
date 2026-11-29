# cloudflare

Verifies public DNS against the records Cloudflare has for our zones. The
tests use standard tools (`dig`, `curl`) and pytest.

## Layout

- `zones/<zone>.zone` – BIND export from Cloudflare (DNS → Records → Import and Export → Export).
- `zones/<zone>.*.csv` – Dashboard CSV export (`name,ttl,type,value`). Used for
  records the BIND export leaves out, such as `NETLIFY` integration records.
- `imports/` – BIND files you can upload under DNS → Records → Import and Export → Import.
  `genetzky.us.netlify.zone` adds the Netlify subdomains as DNS-only CNAMEs.
- `urls.txt` – other URLs that must serve HTTPS, such as GitHub Pages sites.
- `cfdns.py` – parses the exports and wraps `dig` and `curl`.
- `tests/test_dns.py` – tests generated from every record in `zones/`.

To update the checks, replace the export files with new ones. You don't need to change the code.

## Running

Requires `dig` (`bind9-dnsutils`), `curl`, and [uv](https://docs.astral.sh/uv/).

```sh
cd cloudflare
uv run pytest -v
uv run pytest -v --dns-server 9.9.9.9          # use a different resolver (repeatable)
uv run pytest -v -k "mx or txt"                 # subset
```

## What is checked

| Record | Check |
| --- | --- |
| SOA | Primary NS and contact match. The serial and timers are skipped because Cloudflare changes them. |
| NS | The NS set matches, and each listed nameserver answers authoritatively (`aa` flag). |
| MX | The set of (preference, host) pairs matches. |
| TXT | The concatenated strings match (SPF, DKIM, and verification tokens). |
| CNAME/A/AAAA (DNS only) | The public answer matches the export. |
| CNAME/A/AAAA (proxied) | The CNAME isn't exposed, and the name resolves only to [Cloudflare IPs](https://www.cloudflare.com/ips/). |
| NETLIFY (CSV) | The name resolves publicly. |
| Websites (CNAME/A/AAAA without a leading `_`, plus NETLIFY) | `curl https://<name>/` verifies the certificate, follows redirects, and gets a status below 400. |
| `urls.txt` | The same HTTPS check for each listed URL. |
