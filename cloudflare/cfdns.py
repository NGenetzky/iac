"""Helpers for parsing Cloudflare DNS exports and querying DNS with `dig`."""

from __future__ import annotations

import csv
import ipaddress
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ZONES_DIR = Path(__file__).parent / "zones"
CLOUDFLARE_IPS_URLS = (
    "https://www.cloudflare.com/ips-v4",
    "https://www.cloudflare.com/ips-v6",
)


@dataclass(frozen=True)
class Record:
    name: str
    ttl: int
    rtype: str
    value: str
    proxied: bool = False
    tags: dict = field(default_factory=dict, hash=False, compare=False)

    @property
    def id(self) -> str:
        return f"{self.rtype}:{self.name}"


def fqdn(name: str) -> str:
    return name if name.endswith(".") else name + "."


def _split_comment(line: str) -> tuple[str, str]:
    """Split a zone line into (data, comment), ignoring ';' inside quotes."""
    in_quote = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quote = not in_quote
        elif ch == ";" and not in_quote:
            return line[:i], line[i + 1 :]
    return line, ""


def _tokenize(data: str) -> list[str]:
    """Whitespace tokenizer that keeps quoted strings (with quotes) intact."""
    tokens, cur, in_quote = [], "", False
    for ch in data:
        if ch == '"':
            in_quote = not in_quote
            cur += ch
        elif ch.isspace() and not in_quote:
            if cur:
                tokens.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        tokens.append(cur)
    return tokens


def _parse_tags(comment: str) -> dict:
    tags = {}
    for part in comment.split():
        if part.startswith("cf_tags="):
            for kv in part[len("cf_tags=") :].split(","):
                key, _, val = kv.partition(":")
                tags[key] = val
    return tags


def parse_zone_file(path: Path) -> list[Record]:
    """Parse a Cloudflare BIND-style export (one record per line)."""
    records = []
    for raw in path.read_text().splitlines():
        data, comment = _split_comment(raw)
        tokens = _tokenize(data)
        if len(tokens) < 5 or tokens[2] != "IN":
            continue
        name, ttl, _, rtype, *rdata = tokens
        tags = _parse_tags(comment)
        records.append(
            Record(
                name=fqdn(name).lower(),
                ttl=int(ttl),
                rtype=rtype.upper(),
                value=" ".join(rdata),
                proxied=tags.get("cf-proxied") == "true",
                tags=tags,
            )
        )
    return records


def parse_csv_export(path: Path) -> list[Record]:
    """Parse a Cloudflare dashboard CSV export (name,ttl,type,value)."""
    with path.open(newline="") as fh:
        return [
            Record(
                name=fqdn(row["name"]).lower(),
                ttl=int(row["ttl"]),
                rtype=row["type"].upper(),
                value=row["value"],
            )
            for row in csv.DictReader(fh)
        ]


def dig(name: str, rtype: str, server: str | None = None, *flags: str) -> list[str]:
    """Run `dig +short` and return non-empty answer lines."""
    if not shutil.which("dig"):
        raise RuntimeError("`dig` not found; install bind9-dnsutils / bind-utils")
    cmd = ["dig", "+short", "+time=3", "+tries=2", *flags, name, rtype]
    if server:
        cmd.append(f"@{server}")
    for attempt in range(2):
        out = subprocess.run(cmd, capture_output=True, text=True, check=False).stdout
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        errors = [line for line in lines if line.startswith(";;")]
        if not errors:
            return lines
    raise RuntimeError(f"{' '.join(cmd)} failed: {errors}")


def dig_flags(name: str, rtype: str, server: str) -> set[str]:
    """Return the header flags (e.g. {'qr', 'aa', 'rd'}) of a dig response."""
    cmd = ["dig", "+noall", "+comments", "+time=3", "+tries=2", name, rtype, f"@{server}"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if ";; flags:" in line:
            return set(line.split("flags:")[1].split(";")[0].split())
    return set()


def txt_value(rdata: str) -> str:
    """Join the quoted character-strings of a TXT rdata into one string."""
    return "".join(part.strip('"') for part in _tokenize(rdata))


def https_get(url: str, timeout: int = 15) -> tuple[bool, str]:
    """GET url with certificate verification; follow redirects, fail on HTTP >= 400."""
    if "://" not in url:
        url = f"https://{url.rstrip('.')}/"
    cmd = ["curl", "-sS", "-f", "-L", "-o", "/dev/null", "--max-time", str(timeout),
           "-w", "%{http_code} %{url_effective}", url]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0, (proc.stdout + " " + proc.stderr).strip()


def read_urls(path: Path) -> list[str]:
    """Read one URL per line, ignoring blank lines and '#' comments."""
    lines = (line.split("#", 1)[0].strip() for line in path.read_text().splitlines())
    return [line for line in lines if line]


@lru_cache(maxsize=1)
def cloudflare_networks() -> tuple[ipaddress._BaseNetwork, ...]:
    nets = []
    for url in CLOUDFLARE_IPS_URLS:
        out = subprocess.run(["curl", "-fsS", "--max-time", "10", url], capture_output=True, text=True, check=True).stdout
        nets += [ipaddress.ip_network(line) for line in out.split()]
    return tuple(nets)


def is_cloudflare_ip(addr: str) -> bool:
    ip = ipaddress.ip_address(addr)
    return any(ip in net for net in cloudflare_networks())
