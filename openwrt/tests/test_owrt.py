"""Offline tests for the parsers in owrt.py."""

import ipaddress

import owrt

TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0108A8C0:0016 DBE227AA:A7DE 01 00000000:00000000 00:00000000 00000000     0        0 1 1
"""
TCP6 = """\
  sl  local_address                         remote_etc
   0: 00000000000000000000000000000000:0035 0000000000000000FFFF0000DBE227AA:0050 0A
   1: B80D0120000000000000000001000000:0016 00000000000000000000000000000000:0000 0A
"""


def test_parse_proc_net_ipv4():
    ((lip, lport, rip, rport),) = owrt.parse_proc_net(TCP)
    assert (str(lip), lport) == ("192.168.8.1", 22)
    assert (str(rip), rport) == ("170.39.226.219", 42974)
    assert rip in owrt.C2_NETWORK


def test_parse_proc_net_ipv6():
    mapped, plain = owrt.parse_proc_net(TCP6)
    assert mapped[2] == ipaddress.ip_address("170.39.226.219")
    assert plain[0] == ipaddress.ip_address("2001:db8::1")


def test_parse_authorized_keys_skips_options_and_comments():
    text = '# note\ncommand="/bin/sh" ssh-ed25519 AAAAkey me@host\nssh-rsa AAAAother\n'
    assert owrt.parse_authorized_keys(text) == {
        ("ssh-ed25519", "AAAAkey"): "me@host",
        ("ssh-rsa", "AAAAother"): "",
    }
