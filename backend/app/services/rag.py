from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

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

    def search(self, query: str, patient_record: NormalizedPatientRecord) -> list[EvidenceCitation]:
        record_signature = " ".join(
            [
                " ".join(patient_record.medical_history),
                " ".join(patient_record.medications),
                " ".join(f"{key} {value}" for key, value in patient_record.labs.items()),
            ]
        )
        return list(self.retrieve(query, record_signature))
