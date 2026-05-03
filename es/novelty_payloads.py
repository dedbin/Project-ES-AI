"""JSON payload conversions for mined novelty certificate reports."""

from __future__ import annotations

from es.candidates import CandidateReport, candidate_to_certificate
from es.certs import Certificate


def accepted_certificates_from_grid_report(
    report: dict[str, object],
) -> list[Certificate]:
    """Extract accepted certificates from one grid mining report."""
    accepted: list[Certificate] = []
    for residue_report in _list_field(report, "residue_reports"):
        for candidate in _list_field(residue_report, "candidates"):
            if not isinstance(candidate, dict) or candidate.get("status") != "accepted":
                continue
            accepted.append(
                candidate_to_certificate(
                    candidate_report_from_dict(candidate),
                    require_accepted=True,
                )
            )
    return accepted


def candidate_report_from_dict(candidate: dict[str, object]) -> CandidateReport:
    """Rebuild a CandidateReport from its deterministic JSON representation."""
    verification = _dict_field(candidate, "verification")
    return CandidateReport(
        name=str(candidate["name"]),
        modulus=int(candidate["modulus"]),
        residues=tuple(_int_list(candidate["residues"])),
        min_n=int(candidate["min_n"]),
        terms=tuple(str(term) for term in _list_field(candidate, "terms")),
        status=str(candidate["status"]),
        verification_status=str(verification["status"]),
        verification_reasons=tuple(
            str(reason) for reason in _list_field(verification, "reasons")
        ),
        sample_count=int(candidate["sample_count"]),
        samples=tuple(_int_list(candidate["samples"])),
        support_count=int(candidate["support_count"]),
        diagnostics=tuple(
            str(item) for item in _list_field(candidate, "diagnostics")
        ),
    )


def certificates_from_payload(items: list[object]) -> list[Certificate]:
    """Load certificate dataclasses from persisted JSON-compatible objects."""
    return [
        Certificate(
            name=str(item["name"]),
            modulus=int(item["modulus"]),
            residues=tuple(_int_list(item["residues"])),
            min_n=int(item["min_n"]),
            terms=tuple(
                str(term) for term in _list_field(item, "terms")
            ),  # type: ignore[arg-type]
            description=str(item.get("description", "")),
        )
        for item in items
        if isinstance(item, dict)
    ]


def certificate_to_dict(certificate: Certificate) -> dict[str, object]:
    """Convert one certificate to the repository JSON certificate schema."""
    return {
        "name": certificate.name,
        "modulus": certificate.modulus,
        "residues": list(certificate.residues),
        "min_n": certificate.min_n,
        "terms": list(certificate.terms),
        "description": certificate.description,
    }


def _dict_field(value: object, key: str) -> dict[str, object]:
    if not isinstance(value, dict):
        msg = "expected dictionary"
        raise TypeError(msg)
    field = value[key]
    if not isinstance(field, dict):
        msg = f"{key} must be a dictionary"
        raise TypeError(msg)
    return field


def _list_field(value: object, key: str) -> list[object]:
    if not isinstance(value, dict):
        msg = "expected dictionary"
        raise TypeError(msg)
    field = value[key]
    if not isinstance(field, list):
        msg = f"{key} must be a list"
        raise TypeError(msg)
    return field


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
