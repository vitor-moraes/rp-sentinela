"""Read the ACidade ON RSS feed and turn each item into clean article text.

Only the standard library is used: ``xml.etree`` for the feed and ``html.parser``
for the article body. The feed lists only the latest stories, so each run sees a
window, not the full history.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from xml.etree import ElementTree

import requests

from sentinela.config import get_settings
from sentinela.ingestion.pii import mask_cpf

log = logging.getLogger(__name__)

CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
BLOCK_TAGS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "blockquote"}
SKIP_TAGS = {"script", "style", "noscript", "iframe"}

# Site furniture that the article page adds around the text: "related" links, the
# photo credit line, the call to send tips, and the WordPress footer. Only whole lines
# that start with these are removed, so the story itself is never edited.
_FOOTER_LINE = re.compile(
    r"^(Foto:|Faça uma denúncia|O post .+ apareceu primeiro em|Leia mais\b|Leia também\b|Veja também\b)",
    re.IGNORECASE,
)
_LABEL_WITH_ITEM_BELOW = re.compile(r"^(Leia mais|Leia também|Veja também)\b.*:\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class NewsItem:
    guid: str
    url: str
    title: str
    published_at: datetime
    categories: tuple[str, ...]
    body_html: str


class FeedError(RuntimeError):
    """The feed could not be read or is not valid RSS."""


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag in BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def html_to_text(html: str) -> str:
    """Plain text of an article body: no tags, no script or style content, one paragraph per line."""
    parser = _TextExtractor()
    parser.feed(html or "")
    parser.close()
    raw = parser.text().replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in raw.split("\n")]
    return "\n".join(line for line in lines if line)


def drop_footer(text: str) -> str:
    """Remove the site furniture lines. A "Leia mais:" (read more) label on its own line also takes the
    headline on the line below it."""
    kept: list[str] = []
    skip_next = False
    for line in text.split("\n"):
        if skip_next:
            skip_next = False
            continue
        if _FOOTER_LINE.match(line.strip()):
            skip_next = bool(_LABEL_WITH_ITEM_BELOW.match(line.strip()))
            continue
        kept.append(line)
    return "\n".join(kept)


def clean_body(html: str) -> str:
    """Article text as stored: HTML removed, site furniture dropped, CPF numbers masked, CNPJ kept."""
    return mask_cpf(drop_footer(html_to_text(html)))


def parse_feed(xml_bytes: bytes) -> list[NewsItem]:
    """Parse RSS 2.0 items. Items without a guid or a valid date are reported and skipped."""
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise FeedError(f"feed is not valid XML: {exc}") from exc
    channel = root.find("channel")
    if channel is None:
        raise FeedError("feed has no channel element")

    items: list[NewsItem] = []
    for node in channel.findall("item"):
        guid = (node.findtext("guid") or "").strip()
        title = (node.findtext("title") or "").strip()
        url = (node.findtext("link") or "").strip()
        if not guid or not title or not url:
            log.warning("skipping feed item without guid, title or link: %r", title or guid)
            continue
        try:
            published_at = parsedate_to_datetime((node.findtext("pubDate") or "").strip())
        except (TypeError, ValueError):
            log.warning("skipping feed item with invalid date: %s", guid)
            continue
        items.append(
            NewsItem(
                guid=guid,
                url=url,
                title=title,
                published_at=published_at,
                categories=tuple(c.text.strip() for c in node.findall("category") if c.text),
                body_html=node.findtext(f"{CONTENT_NS}encoded") or "",
            )
        )
    return items


def fetch_feed(url: str | None = None, *, session: requests.Session | None = None) -> list[NewsItem]:
    """Download and parse the feed. One retry on a network error; a bad status or feed raises FeedError."""
    settings = get_settings()
    url = url or settings.news_feed_url
    http = session or requests.Session()
    headers = {"User-Agent": f"{settings.project_name}/0.1"}
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            resp = http.get(url, headers=headers, timeout=settings.news_timeout_seconds)
        except requests.RequestException as exc:
            last_error = exc
            continue
        if resp.status_code != 200:
            raise FeedError(f"feed returned HTTP {resp.status_code}")
        return parse_feed(resp.content)
    raise FeedError(f"feed could not be read after one retry: {last_error}")
