import ipaddress, re, socket
from concurrent.futures import ThreadPoolExecutor

BLOCK_PREFIX = {4: 24, 6: 48}
LOOKUP_TIMEOUT = 2
resolver = ThreadPoolExecutor(max_workers=4)
POP_PATTERN = re.compile(r'customer\.([a-z0-9]+)\.(?:isp\.starlink\.com|pop\.starlinkisp\.net)$')


def ipBlock(ip):
    try:
        address = ipaddress.ip_address(ip.strip())
    except (AttributeError, ValueError):
        return None
    return str(ipaddress.ip_network(f'{address}/{BLOCK_PREFIX[address.version]}', strict=False))


def ipPop(ip):
    try:
        match = POP_PATTERN.match(resolver.submit(socket.gethostbyaddr, ip).result(timeout=LOOKUP_TIMEOUT)[0])
    except (OSError, TimeoutError, UnicodeError, TypeError):
        return None
    return match.group(1) if match else None
