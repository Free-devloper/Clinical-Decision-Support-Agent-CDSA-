from __future__ import annotations

from app.config import Settings
from app.models import DiagnosisCandidate, PatientCase, SafetyValidationResult


class SafetyValidator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate(self, case: PatientCase, diagnoses: list[DiagnosisCandidate]) -> SafetyValidationResult:
        unsupported_claims = [diagnosis.label for diagnosis in diagnoses if not diagnosis.citations]
        low_confidence = not diagnoses or diagnoses[0].confidence < self.settings.low_confidence_threshold
        warnings: list[str] = []

        if unsupported_claims:
            warnings.append("One or more diagnostic candidates lack supporting citations.")
        if low_confidence:
            warnings.append("Primary diagnosis is low confidence and should be escalated for review.")
        if "warfarin" in [med.lower() for med in (case.normalized_record.medications if case.normalized_record else [])]:
            warnings.append("Medication list contains high-risk anticoagulant therapy. Validate interactions.")

        return SafetyValidationResult(
            approved=not unsupported_claims,
            low_confidence=low_confidence,
            unsupported_claims=unsupported_claims,
            warnings=warnings,
        )
