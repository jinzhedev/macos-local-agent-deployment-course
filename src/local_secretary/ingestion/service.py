from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import httpx
import yaml

from local_secretary.contracts import DocumentRecord, SourceRecord
from local_secretary.contracts.models import SourceKind
from local_secretary.db import Database, json_text
from local_secretary.retrieval.embeddings import LocalHashEmbedding
from local_secretary.runtime.retry import RetryPolicy, retry_call


@dataclass
class IngestResult:
    created: int = 0
    duplicates: int = 0
    superseded: int = 0
    conflicts: int = 0
    errors: list[str] = field(default_factory=list)

    def merge(self, other: IngestResult) -> None:
        self.created += other.created
        self.duplicates += other.duplicates
        self.superseded += other.superseded
        self.conflicts += other.conflicts
        self.errors.extend(other.errors)


class IngestionService:
    def __init__(self, db: Database, allowlist: frozenset[str] | None = None):
        self.db = db
        self.allowlist = allowlist or frozenset({"example.com", "localhost", "127.0.0.1"})
        self.embedding = LocalHashEmbedding()

    def ingest_sources(self, config_path: Path) -> IngestResult:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        result = IngestResult()
        for item in config.get("sources", []):
            if not item.get("enabled", True):
                continue
            try:
                kind = item["type"]
                if kind == "file":
                    path = (config_path.parent / item["path"]).resolve()
                    result.merge(self.ingest_file(path, title=item.get("title")))
                elif kind == "rss":
                    locator = (
                        item["url"]
                        if "url" in item
                        else str((config_path.parent / item["path"]).resolve())
                    )
                    result.merge(self.ingest_rss(locator))
                elif kind == "url":
                    result.merge(self.ingest_url(item["url"], title=item.get("title")))
                else:
                    result.errors.append(f"unsupported source type: {kind}")
            except Exception as exc:  # source failures must not stop the whole batch
                result.errors.append(f"{item}: {type(exc).__name__}: {exc}")
        return result

    def ingest_file(self, path: Path, title: str | None = None) -> IngestResult:
        if not path.is_file():
            raise FileNotFoundError(path)
        content = path.read_text(encoding="utf-8")
        source = SourceRecord(
            source_id=_stable_id("src", str(path.resolve())),
            kind=SourceKind.FILE,
            locator=path.as_uri(),
            title=title or path.name,
            event_time=datetime.fromtimestamp(path.stat().st_mtime, UTC),
        )
        return self.ingest_text(source, content, effective_at=source.event_time)

    def ingest_rss(self, locator: str) -> IngestResult:
        if locator.startswith(("http://", "https://")):
            self._validate_public_url(locator)
        feed = feedparser.parse(locator)
        if feed.bozo and not feed.entries:
            raise ValueError(f"RSS parse failed: {feed.bozo_exception}")
        result = IngestResult()
        for entry in feed.entries:
            link = entry.get("link") or locator
            if link.startswith(("http://", "https://")):
                self._validate_url_shape(link)
            published = _feed_time(entry.get("published_parsed"))
            source = SourceRecord(
                source_id=_stable_id("src", link),
                kind=SourceKind.RSS,
                locator=link,
                title=entry.get("title") or "RSS item",
                event_time=published,
                metadata={"feed": locator},
            )
            content = _strip_html(entry.get("summary") or entry.get("description") or "")
            if content.strip():
                result.merge(self.ingest_text(source, content, effective_at=published))
        return result

    def ingest_url(self, url: str, title: str | None = None) -> IngestResult:
        self._validate_public_url(url)
        response = retry_call(
            lambda: httpx.get(url, timeout=8, follow_redirects=False),
            RetryPolicy(
                max_attempts=3,
                base_delay_seconds=0.2,
                retryable=(httpx.TimeoutException, httpx.NetworkError),
            ),
        )
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError("redirects are disabled; add the final URL to the allowlist")
        content = _strip_html(response.text)
        source = SourceRecord(
            source_id=_stable_id("src", url),
            kind=SourceKind.URL,
            locator=url,
            title=title or url,
        )
        return self.ingest_text(source, content)

    def ingest_text(
        self,
        source: SourceRecord,
        content: str,
        *,
        effective_at: datetime | None = None,
    ) -> IngestResult:
        normalized = _normalize(content)
        if not normalized:
            raise ValueError("source content is empty after normalization")
        content_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        document_id = f"doc_{content_hash[:16]}"
        now = datetime.now(UTC).isoformat()
        result = IngestResult()
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO sources(
                    source_id, kind, locator, title, fetched_at, event_time, metadata_json
                )
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    title=excluded.title,
                    fetched_at=excluded.fetched_at,
                    event_time=excluded.event_time,
                    metadata_json=excluded.metadata_json
                """,
                (
                    source.source_id,
                    source.kind.value,
                    source.locator,
                    source.title,
                    source.fetched_at.isoformat(),
                    source.event_time.isoformat() if source.event_time else None,
                    json_text(source.metadata),
                ),
            )
            existing = connection.execute(
                "SELECT document_id FROM documents WHERE content_hash = ?", (content_hash,)
            ).fetchone()
            if existing:
                connection.execute(
                    "INSERT OR IGNORE INTO document_sources VALUES(?, ?, ?)",
                    (existing["document_id"], source.source_id, now),
                )
                result.duplicates += 1
                return result

            previous = connection.execute(
                """
                SELECT d.* FROM documents d
                JOIN document_sources ds ON ds.document_id=d.document_id
                WHERE ds.source_id=? AND d.status IN ('current', 'conflict')
                ORDER BY d.version DESC LIMIT 1
                """,
                (source.source_id,),
            ).fetchone()
            version = (previous["version"] + 1) if previous else 1
            status = "current"
            supersedes = previous["document_id"] if previous else None
            if previous:
                same_time = previous["effective_at"] == (
                    effective_at.isoformat() if effective_at else None
                )
                if same_time:
                    status = "conflict"
                    connection.execute(
                        "UPDATE documents SET status='conflict' WHERE document_id=?",
                        (previous["document_id"],),
                    )
                    connection.execute(
                        "UPDATE chunks SET status='conflict' WHERE document_id=?",
                        (previous["document_id"],),
                    )
                    result.conflicts += 1
                else:
                    connection.execute(
                        "UPDATE documents SET status='superseded' WHERE document_id=?",
                        (previous["document_id"],),
                    )
                    connection.execute(
                        "UPDATE chunks SET status='superseded' WHERE document_id=?",
                        (previous["document_id"],),
                    )
                    result.superseded += 1
            document = DocumentRecord(
                document_id=document_id,
                source_id=source.source_id,
                title=source.title,
                content=normalized,
                content_hash=content_hash,
                version=version,
                effective_at=effective_at,
                supersedes=supersedes,
                status=status,
            )
            connection.execute(
                """
                INSERT INTO documents VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.document_id,
                    document.title,
                    document.content,
                    document.content_hash,
                    document.version,
                    document.effective_at.isoformat() if document.effective_at else None,
                    document.supersedes,
                    document.status,
                ),
            )
            connection.execute(
                "INSERT INTO document_sources VALUES(?, ?, ?)",
                (document.document_id, source.source_id, now),
            )
            for position, chunk in enumerate(_chunks(normalized)):
                chunk_id = _stable_id("chk", f"{document_id}:{position}:{chunk}")
                vector = self.embedding.embed(chunk)
                connection.execute(
                    "INSERT INTO chunks VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        chunk_id,
                        document_id,
                        position,
                        document.title,
                        chunk,
                        json_text(vector),
                        document.effective_at.isoformat() if document.effective_at else None,
                        status,
                    ),
                )
                connection.execute(
                    "INSERT INTO chunks_fts(chunk_id, title, content) VALUES(?, ?, ?)",
                    (chunk_id, document.title, chunk),
                )
            result.created += 1
        return result

    def _validate_url_shape(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("only http/https URLs with a hostname are supported")

    def _validate_public_url(self, url: str) -> None:
        self._validate_url_shape(url)
        hostname = (urlparse(url).hostname or "").lower()
        if not any(
            hostname == allowed or hostname.endswith(f".{allowed}") for allowed in self.allowlist
        ):
            raise ValueError(f"host is not in the fetch allowlist: {hostname}")
        if hostname in {"localhost", "127.0.0.1"}:
            return
        for result in socket.getaddrinfo(hostname, None):
            address = ipaddress.ip_address(result[4][0])
            if address.is_private or address.is_loopback or address.is_link_local:
                raise ValueError("public URL resolved to a private or link-local address")


def _stable_id(prefix: str, value: str) -> str:
    return f"{prefix}_{hashlib.sha256(value.encode('utf-8')).hexdigest()[:16]}"


def _normalize(content: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in content.splitlines()]
    return "\n".join(line for line in lines if line)


def _strip_html(content: str) -> str:
    content = re.sub(r"<script\b[^>]*>.*?</script>", " ", content, flags=re.I | re.S)
    content = re.sub(r"<style\b[^>]*>.*?</style>", " ", content, flags=re.I | re.S)
    return re.sub(r"<[^>]+>", " ", content)


def _chunks(content: str, size: int = 700, overlap: int = 80) -> list[str]:
    if len(content) <= size:
        return [content]
    chunks: list[str] = []
    start = 0
    while start < len(content):
        end = min(start + size, len(content))
        chunks.append(content[start:end])
        if end == len(content):
            break
        start = end - overlap
    return chunks


def _feed_time(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime(*value[:6], tzinfo=UTC)  # type: ignore[index]
    except (TypeError, ValueError):
        return None
