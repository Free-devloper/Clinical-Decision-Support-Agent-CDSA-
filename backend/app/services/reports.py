from __future__ import annotations

from io import BytesIO

from app.models import DiagnosticReport


class ReportRenderer:
    def render_text(self, report: DiagnosticReport) -> str:
        diagnoses = "\n".join(
            f"- {item.label} ({item.confidence:.0%}): {item.rationale}"
            for item in report.ranked_diagnoses
        ) or "- No diagnoses produced"
        tests = "\n".join(f"- {test}" for test in report.recommended_tests) or "- None"
        evidence = "\n".join(
            f"- {citation.title} [{citation.source}] {citation.url or ''}".strip()
            for citation in report.evidence
        ) or "- None"
        warnings = "\n".join(f"- {warning}" for warning in report.safety.warnings) or "- None"
        review = (
            f"{'Approved' if report.review_decision.approved else 'Rejected'} by "
            f"{report.review_decision.reviewer_id}"
        ) if report.review_decision else "Not required"
        return (
            f"CDSA Diagnostic Report\n\n"
            f"Case: {report.case_id}\n"
            f"Generated: {report.generated_at.isoformat()}\n\n"
            f"Human Review:\n{review}\n\n"
            f"Summary:\n{report.summary}\n\n"
            f"Ranked Diagnoses:\n{diagnoses}\n\n"
            f"Recommended Tests:\n{tests}\n\n"
            f"Evidence:\n{evidence}\n\n"
            f"Safety Warnings:\n{warnings}\n\n"
            f"Disclaimer:\n{report.disclaimer}\n"
        )

    def render_pdf(self, report: DiagnosticReport) -> str:
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
        except Exception:
            return self.render_text(report)

        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=letter)
        y = 760
        for line in self.render_text(report).splitlines():
            pdf.drawString(40, y, line[:100])
            y -= 16
            if y < 60:
                pdf.showPage()
                y = 760
        pdf.save()
        return buffer.getvalue().hex()
