"""Load lessons from local files or URLs and reduce HTML to readable text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

import requests

from .exa import registrable_domain


class LoaderError(Exception):
    """Raised when a lesson cannot be read."""


@dataclass
class LoadedLesson:
    text: str
    name: str
    input_value: str
    source_url: Optional[str] = None
    source_domain: Optional[str] = None


class _TextExtractor(HTMLParser):
    SKIP_TAGS = {"script", "style", "nav", "noscript", "svg", "template", "head"}
    BLOCK_TAGS = {
        "p", "div", "section", "article", "main", "header", "footer", "aside",
        "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "dl", "dt", "dd",
        "blockquote", "pre", "table", "tr", "td", "th", "br", "hr", "figure",
        "figcaption", "form", "fieldset", "address",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if self._skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth == 0 and data:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
        raw = re.sub(r"[ \t\f\v]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def strip_html(html: str) -> str:
    """Return visible-ish text from HTML, dropping scripts, styles and navigation."""
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    return parser.text()


def _looks_like_html(text: str) -> bool:
    head = text.lstrip()[:300].lower()
    return head.startswith("<!doctype html") or head.startswith("<html") or "<body" in head


def _is_http_url(value: str) -> bool:
    low = value.strip().lower()
    return low.startswith("http://") or low.startswith("https://")


def load_lesson(input_value: str, timeout: int = 20) -> LoadedLesson:
    """Load a lesson from a local file or an http(s) URL."""
    if _is_http_url(input_value):
        try:
            response = requests.get(
                input_value.strip(),
                headers={"User-Agent": "LessonSourceCheck/0.1 (+https://github.com/)"},
                timeout=timeout,
            )
        except requests.Timeout as exc:
            raise LoaderError("Timed out while fetching the lesson URL.") from exc
        except requests.RequestException as exc:
            raise LoaderError(f"Could not fetch the lesson URL ({type(exc).__name__}).") from exc
        if response.status_code >= 400:
            raise LoaderError(f"Could not fetch the lesson URL (HTTP {response.status_code}).")
        final_url = response.url or input_value.strip()
        content_type = (response.headers.get("Content-Type") or "").lower()
        text = response.text
        if "html" in content_type or _looks_like_html(text):
            text = strip_html(text)
        parsed = urlparse(final_url)
        name = Path(parsed.path).stem or parsed.hostname or "lesson"
        host = parsed.hostname or ""
        return LoadedLesson(
            text=text,
            name=name,
            input_value=input_value,
            source_url=final_url,
            source_domain=registrable_domain(host) if host else None,
        )

    path = Path(input_value).expanduser()
    if not path.is_file():
        raise LoaderError(f"Input file not found: {input_value}")
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise LoaderError(f"Could not read input file: {input_value}") from exc
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        text = strip_html(raw)
    elif suffix in (".txt", ".md", ".markdown"):
        text = raw
    else:
        text = strip_html(raw) if _looks_like_html(raw) else raw
    return LoadedLesson(text=text, name=path.stem or "lesson", input_value=input_value)
