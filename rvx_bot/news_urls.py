import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from telegram import Message
from telegram.constants import MessageEntityType


MAX_URLS = 2
URL_IN_TEXT = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>\"']+", re.IGNORECASE)
HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
PUBLIC_PATH = re.compile(r"/[a-zA-Z0-9._~/+-]*")
SENSITIVE_SEGMENT = re.compile(
    r"(?:auth|token|secret|signature|password|api[-_]?key|private|signed|session|reset|invite)"
    r"(?:$|[._=-])",
    re.IGNORECASE,
)
PRIVATE_SUFFIXES = {"local", "localhost", "internal", "intranet", "lan", "home", "onion", "arpa"}


@dataclass(frozen=True)
class LinkSelection:
    urls: tuple[str, ...]
    rejected: int
    unreachable: int
    excess: int


def split_message_links(message: Message) -> tuple[str, list[str]]:
    raw = message.text or message.caption or ""
    spans = []
    encoded = raw.encode("utf-16-le")
    entities = message.entities if message.text else message.caption_entities
    for entity in entities:
        if entity.type not in {MessageEntityType.URL, MessageEntityType.TEXT_LINK}:
            continue
        start = len(encoded[:2 * entity.offset].decode("utf-16-le", errors="ignore"))
        end = len(encoded[:2 * (entity.offset + entity.length)].decode("utf-16-le", errors="ignore"))
        if end > start:
            candidate = entity.url if entity.type == MessageEntityType.TEXT_LINK else raw[start:end]
            spans.append((start, end, candidate or ""))
    entity_spans = tuple(spans)
    for match in URL_IN_TEXT.finditer(raw):
        if not any(match.start() < end and match.end() > start for start, end, _ in entity_spans):
            spans.append((match.start(), match.end(), match[0].rstrip(".,!?;:)]}")))
    cursor = 0
    text_parts = []
    urls = []
    for start, end, url in sorted(spans, key=lambda span: (span[0], -span[1])):
        if start >= cursor:
            text_parts.append(raw[cursor:start])
            text_parts.append(" ")
            urls.append(url)
        cursor = max(cursor, end)
    text_parts.append(raw[cursor:])
    return "".join(text_parts).strip(), urls


def _looks_sensitive(segment: str) -> bool:
    return bool(
        SENSITIVE_SEGMENT.match(segment)
        or re.fullmatch(r"[a-fA-F0-9]{24,}", segment)
        or re.fullmatch(r"[a-zA-Z0-9_]{32,}", segment)
        or (
            len(segment) >= 24
            and re.search(r"[A-Z]", segment)
            and re.search(r"[a-z]", segment)
            and re.search(r"[0-9]", segment)
        )
        or segment.startswith(("AIza", "eyJ", "sk-", "ghp_", "github_pat_", "xoxb-"))
    )


def canonical_public_url(raw: str) -> str | None:
    if len(raw) > 512 or not raw.isascii() or any(ord(char) <= 32 or ord(char) == 127 for char in raw):
        return None
    if not raw or any(char in raw for char in "?#\\%"):
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlsplit(raw)
        host = parsed.hostname or ""
        if parsed.username is not None or parsed.password is not None:
            return None
        if parsed.scheme not in {"https", "http"}:
            return None
        if parsed.port not in (None, 443 if parsed.scheme == "https" else 80):
            return None
    except ValueError:
        return None
    labels = host.split(".")
    if (
        len(labels) < 2 or len(host) > 253
        or not re.fullmatch(r"[a-z]{2,63}", labels[-1])
        or labels[-1] in PRIVATE_SUFFIXES
        or any(_looks_sensitive(label) for label in parsed.netloc.split(".")[:-1])
        or any(not HOST_LABEL.fullmatch(label) for label in labels)
    ):
        return None
    path = parsed.path or "/"
    if not PUBLIC_PATH.fullmatch(path) or any(
        part in {".", ".."} or _looks_sensitive(part) for part in path.split("/")
    ):
        return None
    return urlunsplit((parsed.scheme, host, path, "", ""))


async def _host_verdict(url: str) -> str:
    host = urlsplit(url).hostname
    try:
        records = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(
                host, 443 if url.startswith("https:") else 80, type=socket.SOCK_STREAM,
            ),
            timeout=3,
        )
    except (OSError, asyncio.TimeoutError):
        return "unreachable"
    if not records:
        return "unreachable"
    for record in records:
        address = ipaddress.ip_address(record[4][0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast or address.is_reserved:
            return "rejected"
    return "public"


async def select_public_links(candidates: list[str]) -> LinkSelection:
    unique = tuple(dict.fromkeys(candidates))
    selected = []
    rejected = 0
    for raw in unique[:MAX_URLS]:
        url = canonical_public_url(raw)
        if url is None:
            rejected += 1
        elif url not in selected:
            selected.append(url)
    verdicts = await asyncio.gather(*(_host_verdict(url) for url in selected))
    return LinkSelection(
        tuple(url for url, verdict in zip(selected, verdicts) if verdict == "public"),
        rejected + verdicts.count("rejected"),
        verdicts.count("unreachable"),
        max(0, len(unique) - MAX_URLS),
    )


def verified_sources(metadata: object, requested: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(metadata, dict):
        return ()
    items = metadata.get("urlMetadata") or metadata.get("url_metadata")
    if not isinstance(items, list):
        return ()
    read = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        status = item.get("urlRetrievalStatus") or item.get("url_retrieval_status")
        url = item.get("retrievedUrl") or item.get("retrieved_url")
        if status == "URL_RETRIEVAL_STATUS_SUCCESS" and isinstance(url, str):
            canonical = canonical_public_url(url)
            if canonical in requested:
                read.add(canonical)
    return tuple(url for url in requested if url in read)
