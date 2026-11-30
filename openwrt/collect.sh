#!/usr/bin/env bash
# Snapshot volatile router state over SSH before a reboot or firmware upgrade destroys it.
# Read-only on the router. Does not run netstat (the implant may replace it) and does not
# dump gl-cloud UCI config (it contains the GoodCloud token).
#
# Usage: ./collect.sh [ssh-host] [output-dir]
set -euo pipefail

host="${1:-flint}"
out="${2:-$(dirname "$0")/evidence/${host}-$(date +%Y%m%dT%H%M%S)}"
# Listings can include session-token filenames; keep evidence private.
umask 077
mkdir -p "$out"

ssh_opts=(-o BatchMode=yes -o ConnectTimeout=10 -o LogLevel=ERROR)

grab() {
    local name="$1" cmd="$2"
    echo "collecting $name"
    ssh "${ssh_opts[@]}" "$host" "$cmd" >"$out/$name" 2>&1 || true
}

grab system.txt 'date; uptime; uname -a; cat /etc/glversion /etc/openwrt_release 2>/dev/null'
grab processes.txt 'for p in /proc/[0-9]*; do printf "%s\t%s\t" "${p#/proc/}" "$(readlink $p/exe)"; tr "\0" " " < $p/cmdline 2>/dev/null; echo; done'
grab ps.txt 'ps w'
grab proc-net.txt 'for f in tcp tcp6 udp udp6 unix; do echo "== $f"; cat /proc/net/$f; done'
grab tmp-listing.txt 'ls -laR /tmp /var/run 2>/dev/null'
grab bin-listing.txt 'ls -la /bin /sbin /usr/bin /usr/sbin'
grab overlay-listing.txt 'ls -laR --full-time /overlay/upper 2>/dev/null'
grab firewall.txt 'iptables-save 2>/dev/null; ip6tables-save 2>/dev/null; nft list ruleset 2>/dev/null'
grab autostart.txt 'for f in /etc/crontabs/* /etc/gl_crontabs/crontabs.d/* /etc/rc.local; do echo "== $f"; cat "$f"; done; ls -la /etc/rc.d /overlay/upper/etc/init.d'
grab authorized_keys.txt 'cat /etc/dropbear/authorized_keys /root/.ssh/authorized_keys 2>/dev/null'
grab passwd.txt 'cat /etc/passwd'
grab logread.txt 'logread'
grab dmesg.txt 'dmesg'
grab packages.txt 'opkg list-installed'

echo "saved to $out"
