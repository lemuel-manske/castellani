import asyncio
import ipaddress
import os
import socket
from urllib.parse import urlsplit

from .consts import HOST, HTTPS_PORT, RANDOM_PORT

SOCKS_FAILURE = b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00"
SOCKS_SUCCESS = b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00"


def allow_recording_url(url: str, _: object) -> bool:
    target = urlsplit(url)

    return (
        target.scheme == "https"
        and target.hostname == os.environ["CASTELLANI_RECORDING_HOST"]
        and target.port in (None, 443)
    )


async def copy_stream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(64 * 1024):
            writer.write(chunk)
            await writer.drain()

        writer.write_eof()
    except OSError:
        writer.close()


class ScopedEgress:
    """
    A SOCKS5 proxy that only allows connections to a specific host and port.
    """

    def __init__(self, url: str) -> None:
        parsed = urlsplit(url)

        self.host = parsed.hostname
        self.port = parsed.port or HTTPS_PORT
        self.server: asyncio.Server | None = None
        self.connections: set[asyncio.Task[None]] = set()

    async def start(self) -> str:
        self.server = await asyncio.start_server(self._connect, HOST, RANDOM_PORT)

        return str(self.server.sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

        connections = tuple(self.connections)
        for connection in connections:
            connection.cancel()

        await asyncio.gather(*connections, return_exceptions=True)

    def _connect(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connection = asyncio.create_task(self._relay(reader, writer))
        self.connections.add(connection)
        connection.add_done_callback(self.connections.discard)

    async def _relay(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        remote = None

        try:
            async with asyncio.timeout(10):
                remote_reader, remote = await self._open(reader, writer)

            writer.write(SOCKS_SUCCESS)

            async with asyncio.TaskGroup() as relay:
                relay.create_task(copy_stream(reader, remote))
                relay.create_task(copy_stream(remote_reader, writer))
        except (TimeoutError, OSError, asyncio.IncompleteReadError, ValueError):
            if remote is None:
                writer.write(SOCKS_FAILURE)
        finally:
            writer.close()

            if remote is not None:
                remote.close()

    async def _open(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        version, count = await reader.readexactly(2)
        methods = await reader.readexactly(count)

        if version != 5 or 0 not in methods:
            raise ValueError

        writer.write(b"\x05\x00")
        if await reader.readexactly(4) != b"\x05\x01\x00\x03":
            raise ValueError

        length = (await reader.readexactly(1))[0]
        host = (await reader.readexactly(length)).decode("ascii").lower()
        port = int.from_bytes(await reader.readexactly(2), "big")

        if host != self.host or port != self.port:
            raise ValueError

        loop = asyncio.get_running_loop()
        answers = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [str(answer[4][0]) for answer in answers]

        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global or ip.is_multicast:
                continue

            try:
                return await asyncio.open_connection(address, port)
            except OSError:
                continue

        raise OSError("Approved host is unreachable")


__all__ = ["ScopedEgress", "allow_recording_url"]
