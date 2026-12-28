"""The local network: own addresses, reachability and scan."""
import asyncio, ipaddress, os, socket

from ..models import status


def lan_addresses():
    found = set()
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('8.8.8.8', 80))      # sends nothing; only picks the active interface
            main = s.getsockname()[0]
        except OSError:
            main = None
    ordered = ([main] if main else []) + sorted(found - {main})
    return [a for a in ordered if ipaddress.ip_address(a).is_private
            and not a.startswith(('127.', '169.254.', '192.168.56.'))]


def lan_prefix():
    """Network used by number links: that of the first saved device, else the laptop's own."""
    ip = next((d['ip'] for d in status.info['devices']), None) or next(iter(lan_addresses()), '')
    return ip.rsplit('.', 1)[0] if ip else ''


def allowed(ip):
    """Only addresses on a local network, never the laptop itself."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private and (not a.is_loopback or bool(os.environ.get('PB_ALLOW_LOOPBACK')))


async def reachable(ip, port, timeout=4):
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
        w.close()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def scan():
    """Hosts with port 80 open on the laptop's /24. Nothing is added automatically."""
    mine = lan_addresses()
    ips = [f'{p}.{i}' for p in {a.rsplit('.', 1)[0] for a in mine} for i in range(1, 255)]
    ips = [ip for ip in ips if ip not in mine]
    ok = await asyncio.gather(*(reachable(ip, 80) for ip in ips))
    return [ip for ip, up in zip(ips, ok) if up]
