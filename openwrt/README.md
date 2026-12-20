# openwrt

Read-only checks for OpenWrt / GL.iNet routers over SSH. They look for indicators of
compromise (IOCs) from the GL.iNet GoodCloud incident of 2026-11-20. The tests use pytest and
standard BusyBox tools on the router.

## Layout

- `owrt.py` – SSH wrapper plus parsers for `/proc`, `authorized_keys`, and ELF detection.
- `tests/test_goodcloud_ioc.py` – live checks against the router.
- `tests/test_owrt.py` – offline parser tests.
- `authorized_keys/<host>` – public keys allowed on `<host>` (git-ignored; create it locally,
  e.g. `ssh flint cat /etc/dropbear/authorized_keys > authorized_keys/flint`). If the file is missing, the key
  check is skipped.
- `collect.sh` – saves volatile state (processes, sockets, `/tmp`, firewall, and logs) to
  `evidence/` (git-ignored).

## Running

Requires an SSH alias or `user@host` that logs in as root without a password prompt, plus [uv](https://docs.astral.sh/uv/).

```sh
cd openwrt
./collect.sh flint                     # do this FIRST if you suspect compromise; reboots erase /tmp
uv run pytest -v                       # default host: flint
uv run pytest -v --host root@192.168.8.1 --host other-router
uv run pytest -v -m ioc                # skip hardening recommendations
```

The checks never run `netstat`. On infected devices the implant may replace it with a launcher.
They also never print the `gl-cloud` UCI section, because it contains the GoodCloud token.

## What is checked

| Check | Indicator |
| --- | --- |
| `gl_helper_process` | A process cmdline contains `crond -i /tmp/.log`, GL.iNet's stated indicator. |
| `reverse_shell_process` | An `nc <ip> <port>` process, the `/tmp/f` FIFO, or the C2 network (`170.39.226.0/24`) appears in a process cmdline. |
| `ioc_file` | `/tmp/.log` or `/tmp/f` exists. |
| `netstat_is_busybox` | `/bin/netstat` is no longer a symlink to BusyBox. |
| `c2_sockets` | A TCP or UDP socket in `/proc/net` connects to the C2 network. |
| `c2_in_firewall` / `c2_in_logs` | `iptables`, `nft`, or `logread` mentions the C2 network. |
| `suspicious_autostart` | Cron or `rc.local` references `/tmp`, `nc`, `wget`, `curl`, `base64`, or `\| sh`. |
| `init_scripts_owned_by_packages` | An init script on the writable overlay isn't owned by an opkg package. |
| `elf_in_tmp` / `overlay_elf_owned_by_packages` | An ELF binary is in `/tmp`, or an ELF binary on the overlay isn't owned by a package. |
| `authorized_keys_expected` | The router has an SSH key that isn't in `authorized_keys/<host>`. |
| `only_expected_login_accounts` | An account other than root has a login shell or uid 0. |
| `firmware_built_after_incident` | The kernel build date is not after 2026-11-20. Security firmware postdates the incident. |
| `goodcloud_disabled` (hardening) | GoodCloud remote management is enabled. |

Passing tests don't prove that a device is clean. A reboot or firmware upgrade erases in-memory
evidence, and the security firmware removes only the known implant. If a device was bound to
GoodCloud, rotate the admin and SSH passwords, Wi-Fi keys, VPN keys, and the GoodCloud password
either way. See the [GL.iNet security notice](https://www.gl-inet.com/blogs/blog/glinet-security-notice-2026-11-20).
