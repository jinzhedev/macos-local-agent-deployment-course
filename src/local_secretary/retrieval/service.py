from __future__ import annotations

import json
import re
from dataclasses import dataclass

from local_secretary.contracts import Citation
from local_secretary.db import Database
from local_secretary.retrieval.embeddings import LocalHashEmbedding, cosine


@dataclass(frozen=True)
class RetrievalHit:
    chunk_id: str
    document_id: str
    content: str
    score: float
    citation: Citation


class RetrievalService:
    def __init__(self, db: Database):
        self.db = db
        self.embedding = LocalHashEmbedding()

    def search(
        self, query: str, limit: int = 5, include_conflicts: bool = False
    ) -> list[RetrievalHit]:
        candidates = self.db.all(
            """
            SELECT c.*, s.source_id, s.title AS source_title, s.locator
            FROM chunks c
            JOIN document_sources ds ON ds.document_id=c.document_id
            JOIN sources s ON s.source_id=ds.source_id
            WHERE c.status IN ('current', 'conflict')
            ORDER BY c.document_id, s.source_id
            """
        )
        if not include_conflicts:
            candidates = [row for row in candidates if row["status"] == "current"]
        if not candidates:
            return []
        lexical = self._lexical_ranks(query, include_conflicts)
        query_vector = self.embedding.embed(query)
        vector_order = sorted(
            candidates,
            key=lambda row: cosine(query_vector, json.loads(row["vector_json"])),
            reverse=True,
        )
        vector_ranks = {row["chunk_id"]: rank for rank, row in enumerate(vector_order, start=1)}
        by_chunk: dict[str, dict] = {}
        for row in candidates:
            by_chunk.setdefault(row["chunk_id"], row)
        scored: list[tuple[float, dict]] = []
        for chunk_id, row in by_chunk.items():
            lexical_rank = lexical.get(chunk_id)
            vector_rank = vector_ranks.get(chunk_id)
            score = (1 / (60 + lexical_rank) if lexical_rank else 0) + (
                1 / (60 + vector_rank) if vector_rank else 0
            )
            scored.append((score, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        hits: list[RetrievalHit] = []
        for score, row in scored[:limit]:
            hits.append(
                RetrievalHit(
                    chunk_id=row["chunk_id"],
                    document_id=row["document_id"],
                    content=row["content"],
                    score=score,
                    citation=Citation(
                        source_id=row["source_id"],
                        title=row["source_title"],
                        locator=row["locator"],
                        quote=row["content"][:180],
                        effective_at=row["effective_at"],
                    ),
                )
            )
        return hits

    def _lexical_ranks(self, query: str, include_conflicts: bool) -> dict[str, int]:
        terms = re.findall(r"[\w\u4e00-\u9fff]+", query)
        if not terms:
            return {}
        match_query = " OR ".join(f'"{term}"' for term in terms[:12])
        status_filter = "('current', 'conflict')" if include_conflicts else "('current')"
        rows = self.db.all(
            f"""
            SELECT f.chunk_id, bm25(chunks_fts) AS rank
            FROM chunks_fts f JOIN chunks c ON c.chunk_id=f.chunk_id
            WHERE chunks_fts MATCH ? AND c.status IN {status_filter}
            ORDER BY rank LIMIT 50
            """,  # noqa: S608 - status_filter is selected from fixed literals above
            (match_query,),
        )
        return {row["chunk_id"]: index for index, row in enumerate(rows, start=1)}
