"""Loopback SOCKS connections with the Workspace web address policy."""

import asyncio
import socket
from contextlib import suppress
from ipaddress import ip_address

import httpx

from .web_access import WebAccessError, resolve_web_addresses, web_url

SOCKS_REPLY = b'\x05%s\x00\x01\x00\x00\x00\x00\x00\x00'
CLOSE_TIMEOUT = 1.0


async def read_target(reader, writer) -> tuple[str, int]:
    version, size = await reader.readexactly(2)
    methods = await reader.readexactly(size)
    if version != 5 or 0 not in methods:
        writer.write(b'\x05\xff')
        raise ValueError('Unsupported SOCKS authentication')
    writer.write(b'\x05\x00')
    await writer.drain()
    version, command, _, address_type = await reader.readexactly(4)
    if version != 5 or command != 1:
        raise ValueError('Only SOCKS CONNECT is supported')
    if address_type == 3:
        size = (await reader.readexactly(1))[0]
        host = (await reader.readexactly(size)).decode('ascii')
    elif address_type in (1, 4):
        host = str(ip_address(await reader.readexactly(4 if address_type == 1 else 16)))
    else:
        raise ValueError('Unsupported SOCKS address')
    return host, int.from_bytes(await reader.readexactly(2), 'big')


async def connect_target(host: str, port: int):
    if port not in (80, 443):
        raise WebAccessError('网页工具支持 HTTP 80 和 HTTPS 443 端口。')
    url = web_url(str(httpx.URL(scheme='https' if port == 443 else 'http', host=host, port=port)))
    for address in (await resolve_web_addresses(url))[:4]:
        try:
            async with asyncio.timeout(3):
                return await asyncio.open_connection(address, port, flags=socket.AI_NUMERICHOST)
        except (OSError, TimeoutError):
            continue
    raise WebAccessError('无法建立网站连接。')


async def copy_stream(reader, writer):
    while chunk := await reader.read(65536):
        writer.write(chunk)
        await writer.drain()
    writer.write_eof()


async def close_stream(writer):
    writer.close()
    try:
        async with asyncio.timeout(CLOSE_TIMEOUT):
            await writer.wait_closed()
    except TimeoutError:
        writer.transport.abort()
    except OSError:
        pass


class BrowserNetwork:
    def __init__(self):
        self.server: asyncio.Server | None = None
        self.connections: dict[asyncio.Task, asyncio.StreamWriter] = {}

    async def start(self) -> str:
        self.server = await asyncio.start_server(self.accept, '127.0.0.1', 0)
        port = self.server.sockets[0].getsockname()[1]
        return f'socks5://127.0.0.1:{port}'

    def accept(self, reader, writer):
        if self.server is not None and not self.server.is_serving():
            writer.close()
            return
        task = asyncio.create_task(self.forward(reader, writer))
        self.connections[task] = writer
        task.add_done_callback(lambda finished: self.connections.pop(finished, None))

    async def forward(self, reader, writer):
        upstream = None
        try:
            async with asyncio.timeout(10):
                host, port = await read_target(reader, writer)
                incoming, upstream = await connect_target(host, port)
            writer.write(SOCKS_REPLY % b'\x00')
            async with asyncio.TaskGroup() as streams:
                streams.create_task(copy_stream(incoming, writer))
                streams.create_task(copy_stream(reader, upstream))
        except* (OSError, TimeoutError, ValueError, httpx.InvalidURL, asyncio.IncompleteReadError):
            if upstream is None and not writer.is_closing():
                writer.write(SOCKS_REPLY % b'\x02')
        finally:
            await asyncio.gather(*(close_stream(stream) for stream in (writer, upstream) if stream is not None))

    async def close(self):
        if self.server is not None:
            self.server.close()
        closing = tuple(self.connections.items())
        for task, writer in closing:
            task.cancel()
            writer.close()
        await asyncio.gather(*(task for task, _ in closing), return_exceptions=True)
        if self.server is not None:
            # A reset connection can leave Windows' server shutdown callback pending.
            with suppress(TimeoutError):
                async with asyncio.timeout(CLOSE_TIMEOUT):
                    await self.server.wait_closed()
