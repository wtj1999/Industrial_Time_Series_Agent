"""Outbound HTTP for Workspace web tools."""

import asyncio
import socket
from ipaddress import ip_address, ip_network
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from langchain_core.tools import tool
from markdownify import MarkdownConverter

MAX_WEB_BYTES = 5 * 1024 * 1024
MAX_WEB_REDIRECTS = 8
MAX_WEB_TEXT = 24_000
NAT64 = ip_network('64:ff9b::/96')
LAN_NETWORKS = tuple(ip_network(network) for network in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7',
))
HOP_HEADERS = {
    'connection', 'content-length', 'expect', 'host', 'keep-alive',
    'proxy-authenticate', 'proxy-authorization', 'proxy-connection',
    'te', 'trailer', 'transfer-encoding', 'upgrade',
}


class WebAccessError(ValueError):
    pass


def web_url(value: str) -> httpx.URL:
    if not isinstance(value, str) or len(value) > 4096 or any(ord(char) < 32 for char in value):
        raise WebAccessError('网页地址格式无效。')
    try:
        url = httpx.URL(value.strip())
    except (httpx.InvalidURL, ValueError) as exc:
        raise WebAccessError('网页地址格式无效。') from exc
    if url.scheme not in ('http', 'https') or not url.host or url.userinfo:
        raise WebAccessError('请输入完整的 HTTP 或 HTTPS 网页地址。')
    if url.port not in (None, {'http': 80, 'https': 443}[url.scheme]):
        raise WebAccessError('网页工具支持 HTTP 80 和 HTTPS 443 端口。')
    return url


def is_web_address(value: str) -> bool:
    address = ip_address(value)
    if address.version == 6:
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address.scope_id or address.is_site_local or address.sixtofour or address.teredo or address in NAT64:
            return False
    if any(address in network for network in LAN_NETWORKS):
        return True
    return address.is_global and not (address.is_multicast or address.is_reserved)


async def resolve_web_addresses(url: httpx.URL) -> list[str]:
    port = url.port or (443 if url.scheme == 'https' else 80)
    try:
        answers = await asyncio.get_running_loop().getaddrinfo(url.raw_host.decode('ascii'), port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebAccessError('无法解析网站地址。') from exc
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses:
        raise WebAccessError('网站未解析到 IP 地址。')
    if not all(is_web_address(address) for address in addresses):
        raise WebAccessError('网站解析到了回环、链路本地或其他保留地址。')
    return sorted(addresses, key=lambda address: ':' in address)


def end_to_end_headers(headers: httpx.Headers) -> list[tuple[str, str]]:
    excluded = HOP_HEADERS | {name.strip().lower() for name in headers.get('connection', '').split(',')}
    return [(name, value) for name, value in headers.multi_items() if name not in excluded]


async def request_web(
    url: httpx.URL, *, method: str = 'GET', headers: dict[str, str] | None = None, body: bytes | None = None,
    max_bytes: int = MAX_WEB_BYTES,
) -> httpx.Response:
    """Connect to a validated IP while keeping the original Host and TLS name."""
    addresses = await resolve_web_addresses(url)
    outbound = httpx.Headers(end_to_end_headers(httpx.Headers(headers)))
    outbound['Host'] = url.netloc.decode('ascii')
    outbound['Accept-Encoding'] = 'identity'
    outbound.setdefault('User-Agent', 'Industrial-Workspace/1.0')
    async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
        for address in addresses[:4]:
            try:
                async with client.stream(
                    method, url.copy_with(host=address), headers=outbound, content=body,
                    extensions={'sni_hostname': url.raw_host.decode('ascii')},
                ) as response:
                    encoding = response.headers.get('content-encoding', 'identity').lower().strip()
                    if encoding != 'identity':
                        raise WebAccessError('网站返回了暂不支持的压缩内容。')
                    content = bytearray()
                    async for chunk in response.aiter_raw():
                        if len(content) + len(chunk) > max_bytes:
                            raise WebAccessError(f'网页响应超过 {max_bytes // (1024 * 1024)} MiB。')
                        content.extend(chunk)
                    return httpx.Response(
                        response.status_code, headers=end_to_end_headers(response.headers),
                        content=bytes(content), request=httpx.Request(method, url),
                    )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
    raise WebAccessError('无法建立网站连接，请检查网页地址或网络。')


async def fetch_web(url: str) -> httpx.Response:
    current = web_url(url)
    for _ in range(MAX_WEB_REDIRECTS + 1):
        response = await request_web(current)
        location = response.headers.get('location')
        if response.status_code not in (301, 302, 303, 307, 308) or not location:
            return response
        current = web_url(urljoin(str(current), location))
    raise WebAccessError('网页重定向次数过多。')


def readable_content(response: httpx.Response) -> str:
    media_type = response.headers.get('content-type', '').lower().split(';')[0].strip()
    if media_type in ('text/html', 'application/xhtml+xml'):
        soup = BeautifulSoup(response.content, 'html.parser')
        for tag in soup.find_all(['script', 'style', 'noscript', 'template', 'svg']):
            tag.decompose()
        content = soup.find('main') or soup.find('article') or soup.body or soup
        return MarkdownConverter(heading_style='ATX').convert_soup(content).strip()
    if not media_type or media_type.startswith('text/') or media_type.endswith(('json', 'xml')):
        return response.text.strip()
    raise WebAccessError('网页抓取支持文本、HTML、JSON 和 XML。')


@tool(response_format='content_and_artifact')
async def web_fetch(url: str, timeout: int = 20) -> tuple[str, dict]:
    """Fetch an HTTP(S) page reachable from the Workspace server and return text or Markdown.

    Use browser_use when interactive actions or JavaScript rendering are needed.
    timeout is the total budget in seconds, from 1 to 30.
    """
    try:
        async with asyncio.timeout(min(max(timeout, 1), 30)):
            response = await fetch_web(url)
            if response.is_error:
                return f'抓取失败，网站返回 HTTP {response.status_code}。', {'exit_code': 1}
            content = await asyncio.to_thread(readable_content, response)
        truncated = '\n\n［网页内容已截断］' if len(content) > MAX_WEB_TEXT else ''
        return (
            f'来源 {response.request.url}\n\n{content[:MAX_WEB_TEXT] or "网页未返回可读内容。"}{truncated}',
            {'exit_code': 0},
        )
    except WebAccessError as exc:
        return f'抓取失败。{exc}', {'exit_code': 1}
    except (httpx.HTTPError, TimeoutError, RecursionError):
        return '抓取失败，请检查网站连通性或稍后重试。', {'exit_code': 1}
