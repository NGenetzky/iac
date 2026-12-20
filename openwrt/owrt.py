"""Read-only helpers for inspecting OpenWrt / GL.iNet routers over SSH."""

import ipaddress
import re
import subprocess
from functools import cache
from pathlib import Path

HERE = Path(__file__).parent
AUTHORIZED_KEYS_DIR = HERE / "authorized_keys"

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR"]

# GoodCloud incident, 2026-11-20 (GL.iNet security notice + community forensics).
INCIDENT_DATE = "2026-11-20"
C2_NETWORK = ipaddress.ip_network("170.39.226.0/24")
GL_HELPER_CMDLINE = "crond -i /tmp/.log"
IOC_PATHS = ["/tmp/.log", "/tmp/f"]

SUSPICIOUS_SHELL = re.compile(
    r"/tmp/|\bnc\b|\bncat\b|\bwget\b|\bcurl\b|base64|/dev/tcp|mkfifo|\|\s*(ba)?sh\b|170\.39\.226\."
)


class SSHError(RuntimeError):
    pass


@cache
def run(host, script, timeout=120):
    """Run a POSIX sh script on host and return stdout. Never pass commands that modify state."""
    proc = subprocess.run(
        ["ssh", *SSH_OPTS, host, script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode == 255:
        raise SSHError(proc.stderr.strip())
    return proc.stdout


def processes(host):
    """Return {pid: cmdline} read from /proc (avoids `ps` truncation and replaced binaries)."""
    out = run(
        host,
        "for p in /proc/[0-9]*; do printf '%s\\t' \"${p#/proc/}\"; "
        "tr '\\0' ' ' < \"$p/cmdline\" 2>/dev/null; echo; done",
    )
    procs = {}
    for line in out.splitlines():
        pid, _, cmd = line.partition("\t")
        if cmd.strip():
            procs[int(pid)] = cmd.strip()
    return procs


def _hex_to_ip(hexaddr):
    raw = bytes.fromhex(hexaddr)
    # /proc/net stores each 32-bit word in host (little-endian) byte order.
    raw = b"".join(raw[i : i + 4][::-1] for i in range(0, len(raw), 4))
    ip = ipaddress.ip_address(raw)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def parse_proc_net(text):
    """Yield (local_ip, local_port, remote_ip, remote_port) from /proc/net/{tcp,udp}[6]."""
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 or ":" not in fields[1] or fields[0] == "sl":
            continue
        (lip, lport), (rip, rport) = (f.split(":") for f in fields[1:3])
        yield _hex_to_ip(lip), int(lport, 16), _hex_to_ip(rip), int(rport, 16)


def sockets(host):
    out = run(host, "for f in tcp tcp6 udp udp6; do cat /proc/net/$f 2>/dev/null; done")
    return list(parse_proc_net(out))


def owned_files(host):
    """Paths listed by installed opkg packages."""
    return set(run(host, "cat /usr/lib/opkg/info/*.list 2>/dev/null").split())


def elf_files(host, root):
    """Regular files under root (same filesystem) that start with the ELF magic."""
    out = run(
        host,
        f"cd {root} 2>/dev/null || exit 0; elf=$(printf '\\177ELF'); "
        "find . -xdev -type f | while read -r f; do "
        '[ "$(head -c4 "$f" 2>/dev/null)" = "$elf" ] && echo "${f#.}"; done',
    )
    return out.split()


def parse_authorized_keys(text):
    """Return {(type, base64): comment} for each key line."""
    keys = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        # Skip leading options (e.g. no-port-forwarding,command="...").
        idx = next((i for i, f in enumerate(fields) if f.startswith(("ssh-", "ecdsa-", "sk-"))), None)
        if idx is None or idx + 1 >= len(fields):
            continue
        keys[(fields[idx], fields[idx + 1])] = " ".join(fields[idx + 2 :])
    return keys
