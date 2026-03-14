from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from typing import Protocol
from urllib.parse import urlparse
from xml.etree import ElementTree

import requests
from opensearchpy import OpenSearch, helpers

from app.config import Settings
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


class OpenSearchVectorIndexer:
    def __init__(self, settings: Settings) -> None:
        if not settings.opensearch_url:
            raise ValueError("CDSA_OPENSEARCH_URL is required for OpenSearch indexing.")
        parsed = urlparse(settings.opensearch_url)
        auth = None
        if settings.opensearch_username:
            auth = (settings.opensearch_username, settings.opensearch_password or "")
        self.index_name = settings.opensearch_index
        self.client = OpenSearch(
            hosts=[
                {
                    "host": parsed.hostname,
                    "port": parsed.port or (443 if parsed.scheme == "https" else 80),
                    "scheme": parsed.scheme or "http",
                }
            ],
            http_auth=auth,
            use_ssl=settings.opensearch_use_ssl or parsed.scheme == "https",
            verify_certs=settings.opensearch_verify_certs,
        )
        self._ensure_index()

    def _ensure_index(self) -> None:
        if self.client.indices.exists(index=self.index_name):
            return
        self.client.indices.create(
            index=self.index_name,
            body={
                "mappings": {
                    "properties": {
                        "title": {"type": "text"},
                        "source": {"type": "keyword"},
                        "content": {"type": "text"},
                        "embedding_hint": {"type": "text"},
                        "metadata": {
                            "properties": {
                                "url": {"type": "keyword"},
                                "keywords": {"type": "text"},
                                "pmid": {"type": "keyword"},
                            }
                        },
                    }
                }
            },
        )

    def index(self, chunks: list[DocumentChunk]) -> int:
        actions = [
            {
                "_op_type": "index",
                "_index": self.index_name,
                "_id": chunk.chunk_id,
                "_source": {
                    "title": chunk.title,
                    "source": chunk.source,
                    "content": chunk.content,
                    "embedding_hint": chunk.embedding_hint,
                    "metadata": chunk.metadata,
                },
            }
            for chunk in chunks
        ]
        if not actions:
            return 0
        success, _ = helpers.bulk(self.client, actions, refresh=True)
        return int(success)


class PubMedClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    def search_ids(self, query: str, max_results: int = 10) -> list[str]:
        response = requests.get(
            f"{self.base_url}/esearch.fcgi",
            params={
                "db": "pubmed",
                "term": query,
                "retmax": max_results,
                "retmode": "json",
                "tool": self.settings.ncbi_tool,
                "email": self.settings.ncbi_email,
                "api_key": self.settings.ncbi_api_key,
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json().get("esearchresult", {}).get("idlist", [])

    def fetch_documents(self, ids: list[str]) -> list[LiteratureDocument]:
        if not ids:
            return []
        response = requests.get(
            f"{self.base_url}/efetch.fcgi",
            params={
                "db": "pubmed",
                "id": ",".join(ids),
                "retmode": "xml",
                "tool": self.settings.ncbi_tool,
                "email": self.settings.ncbi_email,
                "api_key": self.settings.ncbi_api_key,
            },
            timeout=30,
        )
        response.raise_for_status()
        root = ElementTree.fromstring(response.text)
        documents: list[LiteratureDocument] = []
        for article in root.findall(".//PubmedArticle"):
            title = "".join(article.findtext(".//ArticleTitle", default="Untitled Article"))
            abstract_parts = [item.text or "" for item in article.findall(".//Abstract/AbstractText")]
            abstract = " ".join(part.strip() for part in abstract_parts if part.strip())
            pmid = article.findtext(".//PMID", default="")
            if not title or not abstract:
                continue
            documents.append(
                LiteratureDocument(
                    title=title,
                    source="PubMed",
                    excerpt=abstract,
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
                    keywords=tuple(self._keywords_from_text(f"{title} {abstract}")),
                )
            )
        return documents

    @staticmethod
    def _keywords_from_text(text: str) -> list[str]:
        tokens = [token.strip(".,;:()").lower() for token in text.split()]
        filtered = [token for token in tokens if len(token) > 4]
        return list(dict.fromkeys(filtered[:8]))


class LiteratureIngestionPipeline:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings
        self.pubmed_client = PubMedClient(settings) if settings else None

    def fetch_sources(self, query_terms: list[str] | None = None, max_results: int = 10) -> list[LiteratureDocument]:
        sources = list(LITERATURE)
        if self.pubmed_client and query_terms:
            for term in query_terms:
                ids = self.pubmed_client.search_ids(term, max_results=max_results)
                sources.extend(self.pubmed_client.fetch_documents(ids))
        return sources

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

    def run(
        self,
        indexer: VectorIndexer,
        query_terms: list[str] | None = None,
        max_results: int = 10,
    ) -> int:
        chunks: list[DocumentChunk] = []
        for document in self.fetch_sources(query_terms=query_terms, max_results=max_results):
            chunks.extend(self.chunk_document(document))
        return indexer.index(chunks)
