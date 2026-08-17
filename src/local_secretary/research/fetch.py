from __future__ import annotations

import html
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

DEFAULT_RESEARCH_HOSTS = frozenset(
    {
        "producthunt.com",
        "www.producthunt.com",
        "github.com",
        "huggingface.co",
    }
)


@dataclass(frozen=True)
class FetchedPage:
    url: str
    text: str


class PublicPageFetcher:
    def __init__(
        self,
        allowed_hosts: frozenset[str] = DEFAULT_RESEARCH_HOSTS,
        *,
        timeout_seconds: float = 12,
        max_characters: int = 24_000,
    ):
        self.allowed_hosts = allowed_hosts
        self.timeout_seconds = timeout_seconds
        self.max_characters = max_characters

    def fetch(self, url: str) -> FetchedPage:
        current_url = url
        response: httpx.Response | None = None
        with httpx.Client(
            follow_redirects=False,
            timeout=self.timeout_seconds,
            headers={"User-Agent": "local-secretary-course/0.5 research-fetch"},
        ) as client:
            for _ in range(4):
                self._validate_url(current_url)
                response = client.get(current_url)
                if not response.is_redirect:
                    break
                location = response.headers.get("location")
                if not location:
                    raise ValueError("research redirect has no location")
                current_url = urljoin(current_url, location)
            else:
                raise ValueError("research page exceeded redirect limit")
        if response is None:
            raise RuntimeError("research request did not produce a response")
        response.raise_for_status()
        final_url = str(response.url)
        self._validate_url(final_url)
        content_type = response.headers.get("content-type", "")
        if not any(kind in content_type for kind in ("text/", "json", "xml", "html")):
            raise ValueError(f"unsupported research content type: {content_type or 'unknown'}")
        text = _visible_text(response.text)[: self.max_characters]
        if not text:
            raise ValueError("research page contains no readable text")
        return FetchedPage(url=final_url, text=text)

    def _validate_url(self, url: str) -> None:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or hostname not in self.allowed_hosts:
            raise ValueError(f"research URL host is not allowed: {hostname or 'missing'}")
        for address in socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM):
            ip = ipaddress.ip_address(address[4][0])
            if not ip.is_global:
                raise ValueError("research URL resolved to a non-public address")


def _visible_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()
