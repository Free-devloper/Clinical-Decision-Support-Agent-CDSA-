from __future__ import annotations

from functools import lru_cache

from app.models import NormalizedPatientRecord


def _normalize_symptoms(symptoms: tuple[str, ...], notes: str) -> set[str]:
    return {item.strip().lower() for item in symptoms if item.strip()} | {
        token.strip(".,").lower() for token in notes.split() if token.strip()
    }


class ClinicalQueryRouter:
    @lru_cache(maxsize=256)
    def route(
        self,
        symptoms: tuple[str, ...],
        notes: str,
        medical_history: tuple[str, ...],
        medications: tuple[str, ...],
        labs_signature: tuple[tuple[str, str], ...],
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        tokens = _normalize_symptoms(symptoms, notes)
        history = {item.lower() for item in medical_history}
        medications_lower = {item.lower() for item in medications}
        labs = {key.lower(): value for key, value in labs_signature}
        specialties: list[str] = []
        retrieval_hints: list[str] = []

        if (
            {"chest", "pain"} & tokens
            or "coronary artery disease" in history
            or float(labs.get("troponin", "0") or 0) >= 0.04
        ):
            specialties.append("cardiology")
            retrieval_hints.extend(["acute coronary syndrome", "troponin", "ischemia"])

        if (
            {"fever", "cough", "dyspnea", "hypotension"} & tokens
            or float(labs.get("wbc", "0") or 0) > 12
            or float(labs.get("oxygen_sat", "100") or 100) < 94
        ):
            specialties.append("internal_medicine")
            retrieval_hints.extend(["infection", "pneumonia", "sepsis"])

        if {"warfarin", "aspirin"} & medications_lower or "warfarin" in medications_lower:
            specialties.append("pharmacy")
            retrieval_hints.extend(["drug interaction", "bleeding risk", "anticoagulant safety"])

        if not specialties:
            specialties.append("internal_medicine")
            retrieval_hints.append("general internal medicine")

        ordered_specialties = tuple(dict.fromkeys(specialties))
        ordered_hints = tuple(dict.fromkeys(retrieval_hints))
        return ordered_specialties, ordered_hints

    def select(self, symptoms: list[str], notes: str, patient_record: NormalizedPatientRecord) -> tuple[list[str], list[str]]:
        specialties, hints = self.route(
            tuple(symptoms),
            notes,
            tuple(patient_record.medical_history),
            tuple(patient_record.medications),
            tuple(sorted((key, value) for key, value in patient_record.labs.items())),
        )
        return list(specialties), list(hints)
