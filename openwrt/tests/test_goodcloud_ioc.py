"""Indicators of compromise for the 2026-11-20 GL.iNet GoodCloud incident.

Every check is read-only. Volatile evidence (processes, sockets, /tmp) is lost on reboot or
firmware upgrade, so run ../collect.sh first if you suspect a compromise.
"""

import re
from datetime import datetime

import pytest

import owrt

pytestmark = pytest.mark.ioc


def test_no_gl_helper_process(host):
    hits = {pid: cmd for pid, cmd in owrt.processes(host).items() if owrt.GL_HELPER_CMDLINE in cmd}
    assert not hits, f"GL.iNet malware indicator running: {hits}"


def test_no_reverse_shell_process(host):
    pattern = re.compile(r"(^|/)(nc|ncat)\s+\d{1,3}(\.\d{1,3}){3}\s+\d+|/tmp/f\b|170\.39\.226\.")
    hits = {pid: cmd for pid, cmd in owrt.processes(host).items() if pattern.search(cmd)}
    assert not hits, f"possible reverse shell: {hits}"


@pytest.mark.parametrize("path", owrt.IOC_PATHS)
def test_no_ioc_file(host, path):
    out = owrt.run(host, f"ls -la {path} 2>/dev/null")
    assert not out.strip(), out


def test_netstat_is_busybox(host):
    # Never execute netstat here: the implant may replace it with a launcher.
    target = owrt.run(host, "readlink /bin/netstat").strip()
    assert target in {"busybox", "/bin/busybox"}, f"/bin/netstat -> {target!r}"


def test_no_c2_sockets(host):
    hits = [s for s in owrt.sockets(host) if s[2] in owrt.C2_NETWORK]
    assert not hits, f"sockets to {owrt.C2_NETWORK}: {hits}"


def test_no_c2_in_firewall(host):
    rules = owrt.run(host, "iptables-save 2>/dev/null; ip6tables-save 2>/dev/null; nft list ruleset 2>/dev/null")
    hits = [line for line in rules.splitlines() if "170.39.226." in line]
    assert not hits, hits


def test_no_c2_in_logs(host):
    log = owrt.run(host, "logread 2>/dev/null")
    hits = [line for line in log.splitlines() if "170.39.226." in line]
    assert not hits, hits


@pytest.mark.parametrize(
    "glob",
    ["/etc/crontabs/*", "/etc/gl_crontabs/crontabs.d/*", "/etc/rc.local"],
)
def test_no_suspicious_autostart(host, glob):
    out = owrt.run(host, f"grep -H -v '^[[:space:]]*#' {glob} 2>/dev/null")
    hits = [line for line in out.splitlines() if owrt.SUSPICIOUS_SHELL.search(line.partition(":")[2])]
    assert not hits, hits


def test_init_scripts_owned_by_packages(host):
    """Init scripts added on the writable overlay must belong to an installed package."""
    out = owrt.run(
        host,
        "cd /overlay/upper 2>/dev/null || exit 0; "
        "for f in etc/init.d/* etc/rc.d/*; do "
        '[ -f "$f" ] || [ -L "$f" ] || continue; '
        'echo "/$f $(readlink -f "/$f")"; done',
    )
    owned = owrt.owned_files(host)
    unowned = []
    for line in out.splitlines():
        path, _, target = line.partition(" ")
        if path not in owned and target not in owned:
            unowned.append(line)
    assert not unowned, unowned


def test_no_elf_in_tmp(host):
    assert not owrt.elf_files(host, "/tmp")


def test_overlay_elf_owned_by_packages(host):
    owned = owrt.owned_files(host)
    unowned = [f for f in owrt.elf_files(host, "/overlay/upper") if f not in owned]
    assert not unowned, unowned


def test_authorized_keys_expected(host):
    allowlist = owrt.AUTHORIZED_KEYS_DIR / host
    if not allowlist.exists():
        pytest.skip(f"create {allowlist} with the public keys allowed on {host}")
    expected = owrt.parse_authorized_keys(allowlist.read_text())
    actual = owrt.parse_authorized_keys(
        owrt.run(host, "cat /etc/dropbear/authorized_keys /root/.ssh/authorized_keys 2>/dev/null")
    )
    unexpected = {k[0]: c for k, c in actual.items() if k not in expected}
    assert not unexpected, f"unexpected authorized_keys entries (type: comment): {unexpected}"


def test_only_expected_login_accounts(host):
    out = owrt.run(host, "cat /etc/passwd")
    shells = {"/bin/ash", "/bin/sh", "/bin/bash"}
    logins = [l.split(":")[0] for l in out.splitlines() if l.split(":")[-1] in shells]
    uid0 = [l.split(":")[0] for l in out.splitlines() if l.split(":")[2:3] == ["0"]]
    assert logins == ["root"], f"accounts with a login shell: {logins}"
    assert uid0 == ["root"], f"uid 0 accounts: {uid0}"


def test_firmware_built_after_incident(host):
    """Security firmware that removes the known implant was published after the incident."""
    version = owrt.run(host, "uname -v").strip()
    match = re.search(r"\w{3} (\w{3}) +(\d+) [\d:]+ (\d{4})", version)
    assert match, version
    built = datetime.strptime(" ".join(match.groups()), "%b %d %Y").date()
    assert built.isoformat() > owrt.INCIDENT_DATE, f"firmware built {built}: {version}"


@pytest.mark.hardening
def test_goodcloud_disabled(host):
    # Only read the enable flag; the section also holds the cloud token.
    enabled = owrt.run(host, "uci -q get gl-cloud.@cloud[0].enable").strip()
    assert enabled != "1", "GoodCloud remote management is enabled"
