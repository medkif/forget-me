"""
Network guard: refuse any network access that leaves this computer. Standard library only.

Docker gives the app container no route out. Run without Docker, nothing outside
the code would stop it reaching the internet, so this guard enforces the rule in
the process itself. It uses a Python audit hook: Python calls `check` before every
socket connect, datagram send and name lookup, and `check` raises PermissionError
unless the other end is this computer (loopback). An audit hook cannot be removed
once installed.

Scope: this guards against accidental network use by our code and the standard
library. It is not a sandbox against hostile code, and it does not cover child
processes (such as the one that opens the browser) or the browser itself (the
page's Content-Security-Policy covers that).
"""

import ipaddress
import socket
import sys

# Audit events whose arguments name the other end, and where that name is.
_ADDRESS_EVENTS = ("socket.connect", "socket.sendto", "socket.sendmsg")   # (socket, address)
_HOST_EVENTS = ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr")  # (host, ...)
_SOCKADDR_EVENTS = ("socket.getnameinfo",)   # (sockaddr, flags)

_installed = False
blocked_attempts = 0   # how many calls were refused; tests read this. Holds no addresses.


def is_loopback_host(host):
    """True for localhost and loopback addresses (127.0.0.0/8, ::1, ::ffff:127.x.x.x)."""
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    name = host.strip().rstrip(".").lower()
    if name == "localhost":
        return True
    if name.startswith("[") and name.endswith("]"):
        name = name[1:-1]
    name = name.split("%", 1)[0]          # IPv6 zone, as in fe80::1%en0
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped     # Python before 3.13 does not count ::ffff:127.0.0.1 as loopback
    return address.is_loopback


def _socket_address_ok(sock, address):
    family = getattr(sock, "family", None)
    if hasattr(socket, "AF_UNIX") and family == socket.AF_UNIX:
        return True                       # a local file path, not a network address
    if family not in (socket.AF_INET, socket.AF_INET6):
        return False                      # no other family is used by the app
    return isinstance(address, tuple) and bool(address) and is_loopback_host(address[0])


def _refuse(event, host):
    global blocked_attempts
    blocked_attempts += 1
    raise PermissionError(f"Forget Me network guard: {event} to {host!r} blocked "
                          "(only this computer may be contacted)")


def check(event, args):
    """The audit hook. Returns for anything allowed, raises PermissionError otherwise."""
    if event in _ADDRESS_EVENTS:
        sock, address = args[0], args[1]
        if event == "socket.sendmsg" and address is None:
            return                        # a connected socket: its connect was already checked
        if not _socket_address_ok(sock, address):
            _refuse(event, address[0] if isinstance(address, tuple) and address else address)
    elif event in _HOST_EVENTS:
        host = args[0]
        if host is None and event == "socket.getaddrinfo":
            return                        # no host: a local (passive) lookup
        if not is_loopback_host(host):
            _refuse(event, host)
    elif event in _SOCKADDR_EVENTS:
        sockaddr = args[0]
        if not (isinstance(sockaddr, tuple) and sockaddr and is_loopback_host(sockaddr[0])):
            _refuse(event, sockaddr[0] if isinstance(sockaddr, tuple) and sockaddr else sockaddr)


def install():
    """Install the guard for the rest of this process. Safe to call more than once."""
    global _installed
    if not _installed:
        sys.addaudithook(check)
        _installed = True
