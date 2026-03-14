from __future__ import annotations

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
    ) -> list[SpecialistOpinion]:
        lowered_symptoms = _lowered(symptoms + notes.split())
        return [
            self._internal_medicine(lowered_symptoms, patient_record, citations),
            self._cardiology(lowered_symptoms, patient_record, citations),
            self._pharmacy(patient_record, citations),
        ]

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
