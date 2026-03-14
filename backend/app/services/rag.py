from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlparse

from opensearchpy import OpenSearch

from app.config import Settings
from app.models import EvidenceCitation, NormalizedPatientRecord


@dataclass(frozen=True)
class LiteratureDocument:
    title: str
    source: str
    excerpt: str
    url: str
    keywords: tuple[str, ...]


LITERATURE = [
    LiteratureDocument(
        title="Chest Pain Evaluation in Adults",
        source="PubMed",
        excerpt="Elevated troponin with ischemic symptoms increases concern for acute coronary syndrome.",
        url="https://pubmed.ncbi.nlm.nih.gov/chest-pain-guidance",
        keywords=("chest pain", "troponin", "coronary", "acs", "cardiac"),
    ),
    LiteratureDocument(
        title="Community Acquired Pneumonia Guideline",
        source="Clinical Guideline",
        excerpt="Fever, cough, leukocytosis, and low oxygen saturation support pneumonia workup.",
        url="https://guidelines.example.org/pneumonia",
        keywords=("fever", "cough", "wbc", "oxygen", "pneumonia"),
    ),
    LiteratureDocument(
        title="Sepsis Screening Essentials",
        source="PubMed",
        excerpt="Persistent infection signs with elevated inflammatory markers warrant sepsis evaluation.",
        url="https://pubmed.ncbi.nlm.nih.gov/sepsis-screening",
        keywords=("fever", "crp", "tachycardia", "sepsis", "infection"),
    ),
    LiteratureDocument(
        title="Anticoagulant and Antiplatelet Safety",
        source="Drug Safety Bulletin",
        excerpt="Combined warfarin and aspirin therapy can raise clinically significant bleeding risk.",
        url="https://drugs.example.org/warfarin-aspirin",
        keywords=("warfarin", "aspirin", "bleeding", "interaction"),
    ),
]


def _tokenize(query: str) -> set[str]:
    return {token.strip(".,").lower() for token in query.split() if token.strip()}


class LiteratureRetriever:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings
        self.index_name = settings.opensearch_index if settings else "medical-literature"
        self._client = self._build_opensearch_client(settings)

    def _build_opensearch_client(self, settings: Settings | None) -> OpenSearch | None:
        if not settings or not settings.opensearch_url:
            return None
        parsed = urlparse(settings.opensearch_url)
        auth = None
        if settings.opensearch_username:
            auth = (settings.opensearch_username, settings.opensearch_password or "")
        return OpenSearch(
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

    @property
    def is_live_enabled(self) -> bool:
        return self._client is not None

    @lru_cache(maxsize=128)
    def retrieve(self, query: str, record_signature: str) -> tuple[EvidenceCitation, ...]:
        tokens = _tokenize(f"{query} {record_signature}")
        ranked: list[tuple[int, LiteratureDocument]] = []
        for document in LITERATURE:
            matches = sum(1 for keyword in document.keywords if keyword in tokens or keyword in query.lower())
            if matches:
                ranked.append((matches, document))
        ranked.sort(key=lambda item: item[0], reverse=True)
        citations = [
            EvidenceCitation(
                title=doc.title,
                source=doc.source,
                excerpt=doc.excerpt,
                url=doc.url,
                score=min(score / 5, 1.0),
            )
            for score, doc in ranked[:4]
        ]
        return tuple(citations)

    @lru_cache(maxsize=256)
    def _live_search(self, query: str, record_signature: str) -> tuple[EvidenceCitation, ...]:
        if not self._client:
            return ()
        if not self._client.indices.exists(index=self.index_name):
            return ()
        response = self._client.search(
            index=self.index_name,
            body={
                "size": 5,
                "query": {
                    "multi_match": {
                        "query": f"{query} {record_signature}".strip(),
                        "fields": ["title^3", "content^2", "embedding_hint", "metadata.keywords"],
                    }
                },
            },
        )
        hits = response.get("hits", {}).get("hits", [])
        citations = []
        for hit in hits:
            source = hit.get("_source", {})
            metadata = source.get("metadata", {})
            citations.append(
                EvidenceCitation(
                    title=source.get("title", "Untitled"),
                    source=source.get("source", "OpenSearch"),
                    excerpt=source.get("content", "")[:320],
                    url=metadata.get("url"),
                    score=float(hit.get("_score", 0.0)),
                )
            )
        return tuple(citations)

    def search(self, query: str, patient_record: NormalizedPatientRecord) -> list[EvidenceCitation]:
        record_signature = " ".join(
            [
                " ".join(patient_record.medical_history),
                " ".join(patient_record.medications),
                " ".join(f"{key} {value}" for key, value in patient_record.labs.items()),
            ]
        )
        if self._client:
            try:
                live = list(self._live_search(query, record_signature))
                if live:
                    return live
            except Exception:
                pass
        return list(self.retrieve(query, record_signature))
