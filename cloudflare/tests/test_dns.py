"""Verify public DNS answers match the Cloudflare exports in ../zones/."""

from collections import defaultdict

import pytest

import cfdns

pytestmark = pytest.mark.network

ZONE_RECORDS = [r for p in sorted(cfdns.ZONES_DIR.glob("*.zone")) for r in cfdns.parse_zone_file(p)]
CSV_RECORDS = [r for p in sorted(cfdns.ZONES_DIR.glob("*.csv")) for r in cfdns.parse_csv_export(p)]


def _grouped(rtype):
    groups = defaultdict(list)
    for r in ZONE_RECORDS:
        if r.rtype == rtype:
            groups[r.name].append(r)
    return sorted(groups.items())


def _params(rtype):
    return [pytest.param(name, recs, id=name) for name, recs in _grouped(rtype)]


def _records(predicate):
    return [pytest.param(r, id=r.id) for r in ZONE_RECORDS if predicate(r)]


def _lower(values):
    return {v.lower() for v in values}


@pytest.mark.parametrize("name,records", _params("SOA"))
def test_soa(name, records, dns_server):
    (expected,) = records
    mname, rname, *_ = expected.value.split()
    answer = cfdns.dig(name, "SOA", dns_server)
    assert len(answer) == 1, answer
    got_mname, got_rname, *_ = answer[0].split()
    # Serial/timers are managed by Cloudflare and change on every edit.
    assert (got_mname.lower(), got_rname.lower()) == (mname.lower(), rname.lower())


@pytest.mark.parametrize("name,records", _params("NS"))
def test_ns(name, records, dns_server):
    assert _lower(cfdns.dig(name, "NS", dns_server)) == _lower(r.value for r in records)


@pytest.mark.parametrize(
    "zone,nameserver",
    [pytest.param(r.name, r.value, id=f"{r.name}@{r.value}") for r in ZONE_RECORDS if r.rtype == "NS"],
)
def test_nameserver_is_authoritative(zone, nameserver):
    assert "aa" in cfdns.dig_flags(zone, "SOA", nameserver)


@pytest.mark.parametrize("name,records", _params("MX"))
def test_mx(name, records, dns_server):
    expected = {(int(p), h.lower()) for p, h in (r.value.split() for r in records)}
    got = {(int(p), h.lower()) for p, h in (line.split() for line in cfdns.dig(name, "MX", dns_server))}
    assert got == expected


@pytest.mark.parametrize("name,records", _params("TXT"))
def test_txt(name, records, dns_server):
    expected = {cfdns.txt_value(r.value) for r in records}
    got = {cfdns.txt_value(line) for line in cfdns.dig(name, "TXT", dns_server)}
    assert got == expected


CLOUDFLARE_DOMAINCONNECT = "api.cloudflare.com/client/v4/dns/domainconnect"


@pytest.mark.parametrize("zone", sorted({r.name for r in ZONE_RECORDS if r.rtype == "SOA"}))
def test_domainconnect(zone, dns_server):
    """Domain Connect discovery points at Cloudflare (served automatically when no CNAME overrides it)."""
    name = f"_domainconnect.{zone}"
    assert cfdns.dig(name, "CNAME", dns_server) == [], "a CNAME overrides Cloudflare's Domain Connect TXT"
    assert [cfdns.txt_value(t) for t in cfdns.dig(name, "TXT", dns_server)] == [CLOUDFLARE_DOMAINCONNECT]


@pytest.mark.parametrize("record", _records(lambda r: r.rtype == "CNAME" and not r.proxied))
def test_cname_dns_only(record, dns_server):
    assert _lower(cfdns.dig(record.name, "CNAME", dns_server)) == {record.value.lower()}


@pytest.mark.parametrize("record", _records(lambda r: r.rtype in ("A", "AAAA") and not r.proxied))
def test_address_dns_only(record, dns_server):
    assert record.value.lower() in _lower(cfdns.dig(record.name, record.rtype, dns_server))


@pytest.mark.parametrize("record", _records(lambda r: r.rtype in ("A", "AAAA", "CNAME") and r.proxied))
def test_proxied_resolves_to_cloudflare(record, dns_server):
    """Proxied records hide their origin; publicly they must be Cloudflare anycast IPs."""
    assert cfdns.dig(record.name, "CNAME", dns_server) == [], "proxied record leaks its CNAME"
    addrs = cfdns.dig(record.name, "A", dns_server) + cfdns.dig(record.name, "AAAA", dns_server)
    assert addrs, f"{record.name} does not resolve"
    assert all(cfdns.is_cloudflare_ip(a) for a in addrs), addrs


@pytest.mark.parametrize("record", [pytest.param(r, id=r.id) for r in CSV_RECORDS if r.rtype == "NETLIFY"])
def test_netlify_resolves(record, dns_server):
    """NETLIFY-type records (Cloudflare integration) should resolve publicly."""
    answer = cfdns.dig(record.name, "A", dns_server) + cfdns.dig(record.name, "AAAA", dns_server)
    assert answer, f"{record.name} (-> {record.value}) does not resolve"


WEB_HOSTS = sorted(
    {r.name for r in ZONE_RECORDS if r.rtype in ("A", "AAAA", "CNAME") and not r.name.startswith("_")}
    | {r.name for r in CSV_RECORDS if r.rtype == "NETLIFY"}
)


@pytest.mark.parametrize("host", WEB_HOSTS)
def test_https(host):
    """Website hosts serve HTTPS with a valid certificate and a non-error response."""
    ok, detail = cfdns.https_get(host)
    assert ok, detail


@pytest.mark.parametrize("url", cfdns.read_urls(cfdns.ZONES_DIR.parent / "urls.txt"))
def test_url(url):
    """Extra websites (e.g. GitHub Pages) listed in urls.txt serve HTTPS successfully."""
    ok, detail = cfdns.https_get(url)
    assert ok, detail
