from __future__ import annotations

from typing import Protocol

from app.models import NormalizedPatientRecord


MOCK_PATIENTS = {
    "patient-001": {
        "demographics": {"name": "Amina Yusuf", "age": "52", "sex": "Female"},
        "medical_history": ["type 2 diabetes", "hypertension"],
        "labs": {"troponin": "0.01", "wbc": "8.1", "hbA1c": "8.4"},
        "medications": ["metformin", "lisinopril"],
        "allergies": ["penicillin"],
    },
    "patient-002": {
        "demographics": {"name": "Daniel Hart", "age": "67", "sex": "Male"},
        "medical_history": ["coronary artery disease", "hyperlipidemia"],
        "labs": {"troponin": "0.42", "ldl": "145", "wbc": "7.2"},
        "medications": ["aspirin", "atorvastatin", "warfarin"],
        "allergies": [],
    },
    "patient-003": {
        "demographics": {"name": "Sara Khan", "age": "34", "sex": "Female"},
        "medical_history": ["asthma"],
        "labs": {"wbc": "14.5", "crp": "12.2", "oxygen_sat": "92"},
        "medications": ["albuterol"],
        "allergies": ["sulfa"],
    },
}


class PatientDataGateway(Protocol):
    def fetch_patient(self, patient_id: str) -> NormalizedPatientRecord:
        ...


class MockPatientGateway:
    def fetch_patient(self, patient_id: str) -> NormalizedPatientRecord:
        payload = MOCK_PATIENTS.get(patient_id)
        if not payload:
            payload = {
                "demographics": {"name": "Unknown Patient", "age": "Unknown", "sex": "Unknown"},
                "medical_history": [],
                "labs": {},
                "medications": [],
                "allergies": [],
            }
        return NormalizedPatientRecord(patient_id=patient_id, **payload)


class FHIRCompatibleGateway:
    """Shape-compatible adapter that can later be backed by a real FHIR endpoint."""

    def __init__(self, fallback_gateway: PatientDataGateway | None = None) -> None:
        self.fallback_gateway = fallback_gateway or MockPatientGateway()

    def fetch_patient(self, patient_id: str) -> NormalizedPatientRecord:
        return self.fallback_gateway.fetch_patient(patient_id)
