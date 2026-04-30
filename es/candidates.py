"""Candidate report structures for mined Erdos-Straus patterns."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from es.certs import Certificate


@dataclass(frozen=True)
class CandidateReport:
    """One mined candidate and its symbolic verification result."""

    name: str
    modulus: int
    residues: tuple[int, ...]
    min_n: int
    terms: tuple[str, ...]
    status: str
    verification_status: str
    verification_reasons: tuple[str, ...]
    sample_count: int
    samples: tuple[int, ...]
    support_count: int | None = None
    diagnostics: tuple[str, ...] = ()


def candidate_to_certificate(
    candidate: CandidateReport,
    *,
    require_accepted: bool = True,
) -> Certificate:
    """Convert a complete candidate report into a certificate record."""
    if require_accepted and (
        candidate.status != "accepted" or candidate.verification_status != "accepted"
    ):
        msg = "candidate must be accepted before conversion"
        raise ValueError(msg)

    if len(candidate.terms) != 3:
        msg = "candidate does not contain exactly three terms"
        raise ValueError(msg)

    return Certificate(
        name=candidate.name,
        modulus=candidate.modulus,
        residues=candidate.residues,
        min_n=candidate.min_n,
        terms=(candidate.terms[0], candidate.terms[1], candidate.terms[2]),
        description="Mined deterministic polynomial candidate.",
    )


def candidate_report_to_dict(candidate: CandidateReport) -> dict[str, object]:
    """Convert one candidate report into JSON-serializable data."""
    return {
        "name": candidate.name,
        "modulus": candidate.modulus,
        "residues": list(candidate.residues),
        "min_n": candidate.min_n,
        "terms": list(candidate.terms),
        "status": candidate.status,
        "verification": {
            "status": candidate.verification_status,
            "reason": _verification_reason(candidate),
            "reasons": list(candidate.verification_reasons),
        },
        "sample_count": candidate.sample_count,
        "samples": list(candidate.samples),
        "support_count": (
            candidate.sample_count
            if candidate.support_count is None
            else candidate.support_count
        ),
        "diagnostics": list(candidate.diagnostics),
    }


def mining_report_to_dict(
    *,
    input_data: str,
    input_records: int,
    selected_records: int,
    modulus: int,
    residue: int,
    candidates: Iterable[CandidateReport],
    primes_only: bool = False,
    min_samples: int = 5,
    max_degree: int = 2,
    max_coeff_height: int = 10_000,
    notes: Iterable[str] = (),
) -> dict[str, object]:
    """Build a top-level JSON candidate report."""
    candidate_list = list(candidates)
    return {
        "version": 1,
        "source": "pattern_mining",
        "input_data": input_data,
        "input_records": input_records,
        "selected_records": selected_records,
        "modulus": modulus,
        "residue": residue,
        "options": {
            "primes_only": primes_only,
            "min_samples": min_samples,
            "max_degree": max_degree,
            "max_coeff_height": max_coeff_height,
        },
        "candidates": [
            candidate_report_to_dict(candidate) for candidate in candidate_list
        ],
        "notes": list(notes),
    }


def branch_mining_report_to_dict(
    *,
    input_data: str,
    input_records: int,
    selected_records: int,
    modulus: int,
    residue: int,
    candidates: Iterable[CandidateReport],
    max_degree: int = 2,
    min_samples: int = 5,
    max_anchor_records: int = 6,
    max_anchor_solutions_per_record: int = 100,
    max_candidates: int = 100,
    max_coeff_height: int = 10_000,
    notes: Iterable[str] = (),
) -> dict[str, object]:
    """Build a JSON report for branch-aware solution bank mining."""
    candidate_list = list(candidates)
    return {
        "version": 1,
        "source": "branch_pattern_mining",
        "input_data": input_data,
        "input_records": input_records,
        "selected_records": selected_records,
        "modulus": modulus,
        "residue": residue,
        "options": {
            "max_degree": max_degree,
            "min_samples": min_samples,
            "max_anchor_records": max_anchor_records,
            "max_anchor_solutions_per_record": max_anchor_solutions_per_record,
            "max_candidates": max_candidates,
            "max_coeff_height": max_coeff_height,
        },
        "candidates": [
            candidate_report_to_dict(candidate) for candidate in candidate_list
        ],
        "notes": list(notes),
    }


def _verification_reason(candidate: CandidateReport) -> str:
    if candidate.status == "accepted":
        return "passed symbolic certificate verification"
    if candidate.verification_reasons:
        return candidate.verification_reasons[0]
    return "no verification details available"
