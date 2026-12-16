"""Safe network tools for chat: single-host ping, single-port check,
subnet calculator. No scanning: one host, one port, short timeout.
Cloud metadata address is always blocked."""
from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
import time

_BLOCKED = {"169.254.169.254", "metadata.google.internal"}
_HOST_RE = re.compile(r"^[A-Za-z0-9._-]{1,253}$")


def _valid_host(host: str) -> str:
    host = (host or "").strip().strip("[]")
    # Leading '-' would be parsed as a ping option (e.g. -f flood).
    if host.startswith("-") or host.lower() in _BLOCKED or not _HOST_RE.match(host):
        raise ValueError("Please give one valid host name or IP address.")
    try:
        ip = ipaddress.ip_address(host)
        if ip in ipaddress.ip_network("169.254.0.0/16"):
            raise ValueError("That address is blocked.")
    except ValueError as exc:
        if "blocked" in str(exc):
            raise
    if False:
        raise ValueError("Please give one valid host name or IP address.")
    return host


def ping(host: str) -> dict:
    host = _valid_host(host)
    t0 = time.time()
    try:
        proc = subprocess.run(
            ["ping", "-c", "1", "-W", "2", host],
            capture_output=True, text=True, timeout=5)
        ms = int((time.time() - t0) * 1000)
        out = proc.stdout + proc.stderr
        m = re.search(r"time[=<]([\d.]+)\s*ms", out)
        return {"host": host, "reachable": proc.returncode == 0,
                "time_ms": float(m.group(1)) if m else ms,
                "detail": out.strip().splitlines()[-1] if out.strip() else ""}
    except Exception as exc:
        return {"host": host, "reachable": False, "time_ms": None,
                "detail": str(exc)}


def port_check(host: str, port: int) -> dict:
    host = _valid_host(host)
    if not (1 <= int(port) <= 65535):
        raise ValueError("Port must be between 1 and 65535.")
    t0 = time.time()
    try:
        with socket.create_connection((host, int(port)), timeout=2.0):
            return {"host": host, "port": int(port), "open": True,
                    "time_ms": int((time.time() - t0) * 1000)}
    except Exception as exc:
        return {"host": host, "port": int(port), "open": False,
                "time_ms": int((time.time() - t0) * 1000), "detail": str(exc)}


def subnet_calc(cidr: str) -> dict:
    net = ipaddress.ip_network(cidr.strip(), strict=False)
    # Arithmetic only: list(net.hosts()) on /0 tries to build 4B entries.
    if net.num_addresses > 2:
        first = net.network_address + 1
        last = net.broadcast_address - 1
    elif net.num_addresses == 2:
        first, last = net.network_address, net.broadcast_address
    else:
        first = last = net.network_address
    return {"network": str(net.network_address), "broadcast": str(net.broadcast_address),
            "netmask": str(net.netmask), "prefix": net.prefixlen,
            "total_addresses": net.num_addresses,
            "usable_hosts": max(net.num_addresses - 2, 0),
            "first_host": str(first), "last_host": str(last)}


def format_result(kind: str, r: dict) -> str:
    if kind == "ping":
        state = "reachable" if r["reachable"] else "not reachable"
        return (f"## Ping {r['host']}\n\n**Summary:** {r['host']} is {state}"
                + (f" ({r['time_ms']} ms)." if r.get("time_ms") else ".")
                + f"\n\n- **Host:** {r['host']}\n- **Result:** {state}\n"
                f"- **Time:** {r.get('time_ms')} ms\n\n"
                "**Suggestion:** Say 'port check <host> <port>' to test a service.")
    if kind == "port":
        state = "open" if r["open"] else "closed / not answering"
        return (f"## Port check {r['host']}:{r['port']}\n\n"
                f"**Summary:** Port {r['port']} on {r['host']} is {state}.\n\n"
                f"- **Time:** {r['time_ms']} ms\n\n"
                "**Suggestion:** If it should be open, check the service, "
                "firewall, and port-forward rule.")
    return (f"## Subnet {r['network']}/{r['prefix']}\n\n"
            f"**Summary:** {r['usable_hosts']} usable hosts.\n\n"
            f"| Item | Value |\n|---|---|\n"
            f"| Network | {r['network']} |\n| Broadcast | {r['broadcast']} |\n"
            f"| Netmask | {r['netmask']} |\n| First host | {r['first_host']} |\n"
            f"| Last host | {r['last_host']} |\n| Total addresses | {r['total_addresses']} |")
