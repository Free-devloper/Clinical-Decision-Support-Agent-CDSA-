from __future__ import annotations

from functools import lru_cache
from typing import Iterable

from app.models import DiagnosisCandidate, EvidenceCitation, NormalizedPatientRecord, SpecialistOpinion


def _lowered(items: Iterable[str]) -> set[str]:
    return {item.lower() for item in items}


def _collect_citations(citations: list[EvidenceCitation], *keywords: str) -> list[EvidenceCitation]:
    lowered_keywords = {keyword.lower() for keyword in keywords}
    return [
        citation
        for citation in citations
        if any(keyword in citation.excerpt.lower() or keyword in citation.title.lower() for keyword in lowered_keywords)
    ] or citations[:2]


class SpecialistAgentSuite:
    def analyze(
        self,
        symptoms: list[str],
        notes: str,
        patient_record: NormalizedPatientRecord,
        citations: list[EvidenceCitation],
        specialties: list[str] | None = None,
    ) -> list[SpecialistOpinion]:
        selected = tuple(specialties or ["internal_medicine", "cardiology", "pharmacy"])
        citation_payload = tuple(
            (
                citation.title,
                citation.source,
                citation.excerpt,
                citation.url or "",
                round(citation.score, 4),
            )
            for citation in citations
        )
        opinions = self._analyze_cached(
            tuple(symptoms),
            notes,
            tuple(patient_record.medical_history),
            tuple(sorted(patient_record.labs.items())),
            tuple(patient_record.medications),
            tuple(patient_record.allergies),
            citation_payload,
            selected,
        )
        return [SpecialistOpinion.model_validate(item) for item in opinions]

    @lru_cache(maxsize=256)
    def _analyze_cached(
        self,
        symptoms: tuple[str, ...],
        notes: str,
        medical_history: tuple[str, ...],
        labs: tuple[tuple[str, str], ...],
        medications: tuple[str, ...],
        allergies: tuple[str, ...],
        citation_payload: tuple[tuple[str, str, str, str, float], ...],
        specialties: tuple[str, ...],
    ) -> tuple[dict, ...]:
        patient_record = NormalizedPatientRecord(
            patient_id="cached-patient",
            medical_history=list(medical_history),
            labs=dict(labs),
            medications=list(medications),
            allergies=list(allergies),
        )
        citations = [
            EvidenceCitation(
                title=title,
                source=source,
                excerpt=excerpt,
                url=url or None,
                score=score,
            )
            for title, source, excerpt, url, score in citation_payload
        ]
        lowered_symptoms = _lowered(list(symptoms) + notes.split())
        analyzers = {
            "internal_medicine": lambda: self._internal_medicine(lowered_symptoms, patient_record, citations),
            "cardiology": lambda: self._cardiology(lowered_symptoms, patient_record, citations),
            "pharmacy": lambda: self._pharmacy(patient_record, citations),
        }
        results = [analyzers[specialty]().model_dump(mode="json") for specialty in specialties if specialty in analyzers]
        return tuple(results)

    def _internal_medicine(
        self,
        symptoms: set[str],
        patient_record: NormalizedPatientRecord,
        citations: list[EvidenceCitation],
    ) -> SpecialistOpinion:
        diagnoses: list[DiagnosisCandidate] = []
        tests: list[str] = []
        wbc = float(patient_record.labs.get("wbc", "0") or 0)
        oxygen = float(patient_record.labs.get("oxygen_sat", "100") or 100)
        if {"fever", "cough"} & symptoms or wbc > 12 or oxygen < 94:
            relevant = _collect_citations(citations, "pneumonia", "infection", "oxygen", "wbc")
            diagnoses.append(
                DiagnosisCandidate(
                    label="Community acquired pneumonia",
                    confidence=0.78,
                    rationale="Respiratory symptoms plus inflammatory markers suggest lower respiratory infection.",
                    citations=relevant,
                )
            )
            tests.extend(["Chest X-ray", "Blood cultures", "Repeat CBC"])
        if "hypotension" in symptoms or ("fever" in symptoms and wbc > 12):
            relevant = _collect_citations(citations, "sepsis", "infection", "crp")
            diagnoses.append(
                DiagnosisCandidate(
                    label="Early sepsis",
                    confidence=0.63,
                    rationale="Infection features with abnormal inflammatory markers justify escalation screening.",
                    citations=relevant,
                )
            )
            tests.extend(["Serum lactate", "CMP", "Urine output monitoring"])
        summary = diagnoses[0].rationale if diagnoses else "No high-priority internal medicine syndrome identified."
        return SpecialistOpinion(
            specialty="internal_medicine",
            summary=summary,
            ranked_diagnoses=diagnoses,
            recommended_tests=sorted(set(tests)),
            citations=citations[:2],
        )

    def _cardiology(
        self,
        symptoms: set[str],
        patient_record: NormalizedPatientRecord,
        citations: list[EvidenceCitation],
    ) -> SpecialistOpinion:
        diagnoses: list[DiagnosisCandidate] = []
        tests: list[str] = []
        troponin = float(patient_record.labs.get("troponin", "0") or 0)
        if "chest" in symptoms or "pain" in symptoms or troponin >= 0.04:
            relevant = _collect_citations(citations, "troponin", "coronary", "cardiac")
            diagnoses.append(
                DiagnosisCandidate(
                    label="Acute coronary syndrome",
                    confidence=0.86 if troponin >= 0.04 else 0.68,
                    rationale="Cardiac symptoms and/or elevated troponin warrant ACS exclusion.",
                    citations=relevant,
                )
            )
            tests.extend(["12-lead ECG", "Repeat troponin", "Cardiology consult"])
        summary = diagnoses[0].rationale if diagnoses else "No strong cardiology signal detected."
        return SpecialistOpinion(
            specialty="cardiology",
            summary=summary,
            ranked_diagnoses=diagnoses,
            recommended_tests=sorted(set(tests)),
            citations=citations[:2],
        )

    def _pharmacy(
        self,
        patient_record: NormalizedPatientRecord,
        citations: list[EvidenceCitation],
    ) -> SpecialistOpinion:
        lowered_meds = _lowered(patient_record.medications)
        diagnoses: list[DiagnosisCandidate] = []
        warnings: list[str] = []
        if {"warfarin", "aspirin"} <= lowered_meds:
            relevant = _collect_citations(citations, "warfarin", "aspirin", "bleeding")
            diagnoses.append(
                DiagnosisCandidate(
                    label="Elevated bleeding risk from anticoagulant therapy",
                    confidence=0.74,
                    rationale="Concurrent warfarin and aspirin therapy increases bleeding risk.",
                    citations=relevant,
                )
            )
            warnings.append("Review need for dual antithrombotic therapy.")
        summary = warnings[0] if warnings else "No major medication interaction signal detected."
        return SpecialistOpinion(
            specialty="pharmacy",
            summary=summary,
            ranked_diagnoses=diagnoses,
            recommended_tests=["Medication reconciliation"] if warnings else [],
            citations=citations[:1],
        )
