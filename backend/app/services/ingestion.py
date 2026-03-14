from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from typing import Protocol

from app.services.rag import LITERATURE, LiteratureDocument


@dataclass
class DocumentChunk:
    chunk_id: str
    title: str
    source: str
    content: str
    metadata: dict[str, str]
    embedding_hint: str


class VectorIndexer(Protocol):
    def index(self, chunks: list[DocumentChunk]) -> int:
        ...


class InMemoryVectorIndexer:
    def __init__(self) -> None:
        self.chunks: list[DocumentChunk] = []

    def index(self, chunks: list[DocumentChunk]) -> int:
        self.chunks.extend(chunks)
        return len(chunks)


class LiteratureIngestionPipeline:
    def fetch_sources(self) -> list[LiteratureDocument]:
        return list(LITERATURE)

    def clean_document(self, document: LiteratureDocument) -> str:
        return " ".join(document.excerpt.split())

    def chunk_document(self, document: LiteratureDocument) -> list[DocumentChunk]:
        cleaned = self.clean_document(document)
        chunk_id = sha1(f"{document.title}:{cleaned}".encode("utf-8")).hexdigest()
        return [
            DocumentChunk(
                chunk_id=chunk_id,
                title=document.title,
                source=document.source,
                content=cleaned,
                metadata={"url": document.url, "keywords": ",".join(document.keywords)},
                embedding_hint=" ".join(document.keywords),
            )
        ]

    def run(self, indexer: VectorIndexer) -> int:
        chunks: list[DocumentChunk] = []
        for document in self.fetch_sources():
            chunks.extend(self.chunk_document(document))
        return indexer.index(chunks)
