"""Finds phones running CCnC on the local network (Wi-Fi or USB tethering) by UDP broadcast."""
import ipaddress
import socket
import time
from dataclasses import dataclass

from .protocol import DISCOVERY_PORT

try:
    import psutil
except ImportError:  # psutil is optional
    psutil = None


@dataclass(frozen=True)
class Device:
    name: str
    host: str
    port: int
    busy: bool


def _broadcast_addresses() -> set[str]:
    targets = {"255.255.255.255"}
    if psutil is None:
        return targets
    try:
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family != socket.AF_INET or not a.netmask:
                    continue
                if a.address.startswith("127."):
                    continue
                try:
                    net = ipaddress.IPv4Network(f"{a.address}/{a.netmask}", strict=False)
                except ValueError:
                    continue
                if net.prefixlen < 31:
                    targets.add(str(net.broadcast_address))
    except Exception:
        pass
    return targets


def discover(timeout: float = 1.0, extra_hosts: tuple[str, ...] = ()) -> list[Device]:
    """Sends a request to all networks and collects answers for timeout seconds."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.2)
    found: dict[str, Device] = {}
    try:
        for target in _broadcast_addresses() | set(extra_hosts):
            try:
                sock.sendto(b"CCNC?", (target, DISCOVERY_PORT))
            except OSError:
                pass
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, (host, _) = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            parts = data.decode("utf-8", "replace").split("|")
            if len(parts) >= 4 and parts[0] == "CCNC!":
                try:
                    found[host] = Device(parts[1], host, int(parts[2]), parts[3] == "1")
                except ValueError:
                    pass
    finally:
        sock.close()
    return sorted(found.values(), key=lambda d: d.name)
