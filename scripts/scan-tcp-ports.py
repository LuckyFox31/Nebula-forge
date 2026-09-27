#!/usr/bin/env python3
"""Scans every TCP port of an address from this Mac, the way a bot on the Internet would.

Prints the open ports, one per line. Exits with 0 when no port is open, 1 otherwise.
Only the Python standard library is used: nothing to install on the Mac.

Usage: scripts/scan-tcp-ports.py <address>
"""

import asyncio
import resource
import sys

# A port is open when the TCP handshake completes. A refused or dropped connection
# (UFW drops it: the attempt times out) counts as closed.
CONNECT_TIMEOUT_SECONDS = 1.5
CONCURRENCY = 2000
RESERVED_FILES = 64


def raise_open_files_limit():
    """Allows one socket per concurrent attempt, and returns how many can run at once."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted = CONCURRENCY + RESERVED_FILES
    if hard != resource.RLIM_INFINITY:
        wanted = min(wanted, hard)
    if soft < wanted:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
            soft = wanted
        except (ValueError, OSError):
            pass
    return max(1, min(CONCURRENCY, soft - RESERVED_FILES))


async def is_open(address, port, slots):
    async with slots:
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(address, port), CONNECT_TIMEOUT_SECONDS
            )
        except (OSError, asyncio.TimeoutError):
            return False
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        return True


async def scan(address, concurrency):
    slots = asyncio.Semaphore(concurrency)
    ports = range(1, 65536)
    results = await asyncio.gather(*(is_open(address, port, slots) for port in ports))
    return [port for port, open_ in zip(ports, results) if open_]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    open_ports = asyncio.run(scan(sys.argv[1], raise_open_files_limit()))
    for port in open_ports:
        print(port)
    sys.exit(1 if open_ports else 0)


if __name__ == "__main__":
    main()
