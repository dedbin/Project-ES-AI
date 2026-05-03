"""Family-aware certificate reduction, deduplication, and review output."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import lcm
import re

import sympy as sp
from sympy.core.sympify import SympifyError

from es.certs import Certificate, CertificateReport, verify_certificate
from es.coverage import coverage_delta, coverage_report


RankScore = tuple[int, int, int, int, str]


@dataclass(frozen=True)
class CandidateSource:
    """One raw candidate plus optional empirical support metadata."""

    certificate: Certificate
    raw_index: int = 0
    support_count: int = 0
    samples: tuple[int, ...] = ()
    source_path: str = ""


@dataclass(frozen=True)
class CandidateEvaluation:
    """Curation status for one raw candidate."""

    source: CandidateSource
    status: str
    reason: str
    reduced: Certificate | None = None
    verification: CertificateReport | None = None
    family_key: tuple[int, ...] = ()
    coverage_gain: tuple[int, ...] = ()
    score: RankScore = (0, 0, 0, 0, "")
    support_samples: tuple[int, ...] = ()


@dataclass(frozen=True)
class FamilySelection:
    """Selected representative and discarded alternatives for one family."""

    selected: CandidateEvaluation
    alternatives: tuple[CandidateEvaluation, ...]


@dataclass(frozen=True)
class CurationResult:
    """Complete deterministic curation result."""

    coverage_modulus: int
    base_covered: tuple[int, ...]
    selected_families: tuple[FamilySelection, ...]
    skipped: tuple[CandidateEvaluation, ...]
    coverage_delta: dict[str, object]


def reduce_certificate_family(
    certificate: Certificate,
) -> tuple[Certificate, CertificateReport]:
    """Reduce a verified certificate to the smallest divisor family that verifies."""
    raw_report = verify_certificate(certificate)
    if not raw_report.accepted:
        reasons = "; ".join(raw_report.reasons) or "raw candidate was rejected"
        msg = f"cannot reduce rejected certificate {certificate.name}: {reasons}"
        raise ValueError(msg)

    for divisor in _divisors(certificate.modulus):
        residues = tuple(sorted({residue % divisor for residue in certificate.residues}))
        if (
            _already_reduced(certificate)
            and divisor == certificate.modulus
            and residues == certificate.residues
        ):
            return (certificate, verify_certificate(certificate))

        reduced = Certificate(
            name=_reduced_name(certificate, divisor, residues),
            modulus=divisor,
            residues=residues,
            min_n=certificate.min_n,
            terms=certificate.terms,
            description=_reduced_description(certificate),
        )
        report = verify_certificate(reduced)
        if report.accepted:
            return (reduced, report)

    msg = f"no verifying divisor family found for {certificate.name}"
    raise ValueError(msg)


def curate_certificate_sources(
    base_certificates: Sequence[Certificate],
    candidate_sources: Sequence[CandidateSource],
    *,
    coverage_modulus: int,
) -> CurationResult:
    """Reduce, deduplicate, and rank candidate sources against a base bank."""
    _validate_positive_int(coverage_modulus, "coverage_modulus")

    base_list = list(base_certificates)
    base_report = coverage_report(base_list, coverage_modulus)
    base_covered = tuple(_int_list(base_report["covered"]))
    base_covered_set = set(base_covered)

    grouped: dict[tuple[int, ...], list[CandidateEvaluation]] = {}
    skipped: list[CandidateEvaluation] = []
    for source in candidate_sources:
        evaluation = evaluate_candidate_source(
            source,
            base_covered=base_covered_set,
            coverage_modulus=coverage_modulus,
        )
        if evaluation.status == "accepted":
            grouped.setdefault(evaluation.family_key, []).append(evaluation)
        else:
            skipped.append(evaluation)

    selected: list[FamilySelection] = []
    for family_key in sorted(grouped):
        family_evaluations = sorted(grouped[family_key], key=lambda item: item.score)
        selected.append(
            FamilySelection(
                selected=family_evaluations[0],
                alternatives=tuple(family_evaluations[1:]),
            )
        )

    selected.sort(key=_selection_sort_key)
    selected_certificates = [
        _require_reduced(selection.selected) for selection in selected
    ]
    delta = coverage_delta(base_list, selected_certificates, coverage_modulus)
    return CurationResult(
        coverage_modulus=coverage_modulus,
        base_covered=base_covered,
        selected_families=tuple(selected),
        skipped=tuple(skipped),
        coverage_delta=delta,
    )


def selected_certificates(result: CurationResult) -> list[Certificate]:
    """Return selected reduced certificates from a curation result."""
    return [_require_reduced(selection.selected) for selection in result.selected_families]


def evaluate_candidate_source(
    source: CandidateSource,
    *,
    base_covered: set[int],
    coverage_modulus: int,
) -> CandidateEvaluation:
    """Evaluate one source for reduction and curation."""
    raw_report = verify_certificate(source.certificate)
    if not raw_report.accepted:
        return CandidateEvaluation(
            source=source,
            status="rejected",
            reason="raw candidate failed symbolic verification",
            verification=raw_report,
        )

    try:
        reduced, reduced_report = reduce_certificate_family(source.certificate)
    except ValueError as exc:
        return CandidateEvaluation(
            source=source,
            status="rejected",
            reason=str(exc),
            verification=raw_report,
        )

    family_key = covered_residues_for_certificate(reduced, coverage_modulus)
    coverage_gain = tuple(sorted(set(family_key) - base_covered))
    score = ranking_score(reduced, source)
    support_samples = (
        source.samples if source.samples else support_samples_for_certificate(reduced)
    )
    if not coverage_gain:
        return CandidateEvaluation(
            source=source,
            status="base_covered",
            reason="family adds no residues beyond the current base bank",
            reduced=reduced,
            verification=reduced_report,
            family_key=family_key,
            coverage_gain=coverage_gain,
            score=score,
            support_samples=support_samples,
        )

    return CandidateEvaluation(
        source=source,
        status="accepted",
        reason="selected candidate family is novel relative to the base bank",
        reduced=reduced,
        verification=reduced_report,
        family_key=family_key,
        coverage_gain=coverage_gain,
        score=score,
        support_samples=support_samples,
    )


def covered_residues_for_certificate(
    certificate: Certificate,
    coverage_modulus: int,
) -> tuple[int, ...]:
    """Return residues modulo coverage_modulus fully covered by one certificate."""
    _validate_positive_int(coverage_modulus, "coverage_modulus")
    _validate_positive_int(certificate.modulus, "certificate.modulus")

    common_modulus = lcm(coverage_modulus, certificate.modulus)
    certificate_residues = set(certificate.residues)
    covered: list[int] = []
    for residue in range(coverage_modulus):
        lifts = range(residue, common_modulus, coverage_modulus)
        if all(lift % certificate.modulus in certificate_residues for lift in lifts):
            covered.append(residue)
    return tuple(covered)


def ranking_score(certificate: Certificate, source: CandidateSource) -> RankScore:
    """Rank representatives by degree, height, expression length, support, name."""
    degree, coefficient_height = _formula_complexity(certificate.terms)
    expression_length = sum(len(term.replace(" ", "")) for term in certificate.terms)
    return (
        degree,
        coefficient_height,
        expression_length,
        -source.support_count,
        source.certificate.name,
    )


def support_samples_for_certificate(
    certificate: Certificate,
    *,
    limit: int = 5,
) -> tuple[int, ...]:
    """Generate small deterministic sample n values from the reduced family."""
    _validate_positive_int(limit, "limit")
    samples: list[int] = []
    lower = max(certificate.min_n, 3)
    for residue in certificate.residues:
        k0 = max(0, _ceil_div(lower - residue, certificate.modulus))
        first = certificate.modulus * k0 + residue
        for offset in range(limit):
            samples.append(first + offset * certificate.modulus)
    return tuple(sorted(set(samples))[:limit])


def _selection_sort_key(selection: FamilySelection) -> tuple[int, int, int, str]:
    reduced = _require_reduced(selection.selected)
    first_residue = selection.selected.family_key[0]
    return (
        first_residue,
        len(selection.selected.family_key),
        reduced.modulus,
        selection.selected.source.certificate.name,
    )


def _require_reduced(evaluation: CandidateEvaluation) -> Certificate:
    if evaluation.reduced is None:
        msg = "accepted evaluation is missing reduced certificate"
        raise ValueError(msg)
    return evaluation.reduced


def _formula_complexity(terms: Sequence[str]) -> tuple[int, int]:
    n_symbol = sp.Symbol("n", integer=True)
    degree = 0
    coefficient_height = 0
    for term in terms:
        try:
            expr = sp.sympify(term, locals={"n": n_symbol}, evaluate=False)
        except (SympifyError, SyntaxError, TypeError):
            return (10**9, 10**9)
        numerator, denominator = sp.together(expr).as_numer_denom()
        for part in (numerator, denominator):
            try:
                polynomial = sp.Poly(sp.expand(part), n_symbol, domain=sp.QQ)
            except sp.polys.polyerrors.PolynomialError:
                return (10**9, 10**9)
            degree = max(degree, int(polynomial.degree()))
            for coefficient in polynomial.all_coeffs():
                if not coefficient.is_Rational:
                    return (10**9, 10**9)
                coefficient_height = max(
                    coefficient_height,
                    abs(int(coefficient.p)),
                    abs(int(coefficient.q)),
                )
    return (degree, coefficient_height)


def _divisors(value: int) -> tuple[int, ...]:
    _validate_positive_int(value, "value")
    small: list[int] = []
    large: list[int] = []
    divisor = 1
    while divisor * divisor <= value:
        if value % divisor == 0:
            small.append(divisor)
            paired = value // divisor
            if paired != divisor:
                large.append(paired)
        divisor += 1
    return tuple(small + list(reversed(large)))


def _reduced_name(
    certificate: Certificate,
    modulus: int,
    residues: Sequence[int],
) -> str:
    residue_label = "_".join(str(residue) for residue in residues)
    return (
        f"family_mod_{modulus}_residues_{residue_label}_"
        f"{_slug(certificate.name)}"
    )


def _reduced_description(certificate: Certificate) -> str:
    residues = ",".join(str(residue) for residue in certificate.residues)
    return (
        f"Reduced family from {certificate.name}; source modulus "
        f"{certificate.modulus}, source residues {residues}. Novel relative to "
        "the current base certificate bank, not a global literature claim."
    )


def _already_reduced(certificate: Certificate) -> bool:
    return certificate.description.startswith("Reduced family from ")


def _slug(value: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z]+", "_", value).strip("_").lower()
    return slug or "candidate"


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def _validate_positive_int(value: int, name: str) -> None:
    if type(value) is not int or value <= 0:
        msg = f"{name} must be a positive integer"
        raise ValueError(msg)
