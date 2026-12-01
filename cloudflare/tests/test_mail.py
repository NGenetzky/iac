"""Public checks that inbound mail and sender authentication are configured correctly."""

import base64
import re
import socket
import subprocess

import pytest

import cfdns

pytestmark = pytest.mark.network

ZONE_RECORDS = [r for p in sorted(cfdns.ZONES_DIR.glob("*.zone")) for r in cfdns.parse_zone_file(p)]
MX_RECORDS = [r for r in ZONE_RECORDS if r.rtype == "MX"]
MAIL_DOMAINS = sorted({r.name for r in MX_RECORDS})
DKIM_RECORDS = [r for r in ZONE_RECORDS if r.rtype == "TXT" and "._domainkey." in r.name]
SPF_DNS_LOOKUP_LIMIT = 10  # RFC 7208 section 4.6.4


def _mx_host(record):
    return record.value.split()[1]


def _txt(name):
    return [cfdns.txt_value(line) for line in cfdns.dig(name, "TXT")]


def _spf(domain):
    return [t for t in _txt(domain) if t.lower().startswith("v=spf1")]


def _spf_lookups(domain, seen=None):
    """Count DNS-querying SPF terms (include/a/mx/ptr/exists/redirect), recursing into includes."""
    seen = seen if seen is not None else set()
    if domain in seen:
        return 0
    seen.add(domain)
    records = _spf(domain)
    if not records:
        return 0
    count = 0
    for term in records[0].split()[1:]:
        term = term.lstrip("+-~?").lower()
        name, arg = re.match(r"([a-z0-9]+)[:=/]?(.*)", term).groups()
        if name in ("include", "redirect"):
            count += 1 + _spf_lookups(arg, seen)
        elif name in ("a", "mx", "ptr", "exists"):
            count += 1
    return count


@pytest.fixture(scope="session")
def smtp_reachable():
    """Many networks block outbound port 25; skip live SMTP checks there."""
    try:
        socket.create_connection(("gmail-smtp-in.l.google.com", 25), timeout=5).close()
    except OSError:
        pytest.skip("outbound TCP/25 is blocked from this network")


@pytest.mark.parametrize("host", sorted({_mx_host(r) for r in MX_RECORDS}))
def test_mx_host_resolves(host):
    assert cfdns.dig(host, "A") or cfdns.dig(host, "AAAA"), f"MX host {host} has no address"


@pytest.mark.parametrize("host", sorted({_mx_host(r) for r in MX_RECORDS}))
def test_mx_host_starttls(host, smtp_reachable):
    """MX accepts SMTP and offers STARTTLS with a certificate valid for its hostname."""
    proc = subprocess.run(
        ["openssl", "s_client", "-brief", "-starttls", "smtp", "-connect", f"{host.rstrip('.')}:25",
         "-verify_return_error", "-verify_hostname", host.rstrip(".")],
        input="QUIT\n", capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("domain", MAIL_DOMAINS)
def test_spf(domain):
    records = _spf(domain)
    assert len(records) == 1, f"expected exactly one SPF record, got {records}"
    assert records[0].split()[-1] in ("-all", "~all"), "SPF should end with -all or ~all"
    assert _spf_lookups(domain) <= SPF_DNS_LOOKUP_LIMIT


@pytest.mark.parametrize("record", [pytest.param(r, id=r.name) for r in DKIM_RECORDS])
def test_dkim_key(record):
    """Published DKIM key is a valid RSA public key of at least 1024 bits."""
    tags = dict(t.strip().split("=", 1) for t in cfdns.txt_value(record.value).split(";") if "=" in t)
    der = base64.b64decode(tags["p"])
    proc = subprocess.run(
        ["openssl", "pkey", "-pubin", "-inform", "DER", "-noout", "-text"],
        input=der, capture_output=True, check=True,
    )
    bits = int(re.search(rb"\((\d+) bit\)", proc.stdout).group(1))
    assert bits >= 1024


@pytest.mark.parametrize("domain", MAIL_DOMAINS)
def test_dmarc(domain):
    records = [t for t in _txt(f"_dmarc.{domain}") if t.startswith("v=DMARC1")]
    assert len(records) == 1, f"expected one DMARC record at _dmarc.{domain}, got {records}"
    tags = dict(t.strip().split("=", 1) for t in records[0].split(";") if "=" in t)
    assert tags.get("p") in ("none", "quarantine", "reject")
