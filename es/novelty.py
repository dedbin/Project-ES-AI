"""Bounded novelty classification for symbolic certificate banks."""

from __future__ import annotations

from collections.abc import Sequence
from math import lcm

import sympy as sp
from sympy.core.sympify import SympifyError

from es.certs import Certificate, verify_certificate
from es.coverage import coverage_delta

NOVELTY_STATUS_NEW = "new"
NOVELTY_STATUS_DUPLICATE = "duplicate"
NOVELTY_STATUS_REFINEMENT = "refinement"
NOVELTY_STATUS_BOUNDED_LIFT = "bounded_lift"
NOVELTY_STATUS_UNKNOWN = "unknown_equivalence"


def classify_certificate_bank(
    base_certificates: Sequence[Certificate],
    candidate_certificates: Sequence[Certificate],
    *,
    lift_bound: int,
    coverage_modulus: int,
) -> dict[str, object]:
    """Classify candidate certificates against a base certificate bank."""
    _validate_positive_int(lift_bound, "lift_bound")
    _validate_positive_int(coverage_modulus, "coverage_modulus")

    base_list = list(base_certificates)
    candidate_list = list(candidate_certificates)
    accepted_base = _accepted_certificates(base_list)

    candidate_reports: list[dict[str, object]] = []
    accepted_candidates: list[Certificate] = []
    for candidate in candidate_list:
        verification = verify_certificate(candidate)
        if verification.accepted:
            accepted_candidates.append(candidate)
            candidate_newly_covered = _newly_covered(
                accepted_base,
                [candidate],
                coverage_modulus,
            )
        else:
            candidate_newly_covered = []

        novelty_status, witness = classify_certificate(
            accepted_base,
            candidate,
            accepted=verification.accepted,
            newly_covered=candidate_newly_covered,
            lift_bound=lift_bound,
        )
        candidate_reports.append(
            {
                "name": candidate.name,
                "accepted": verification.accepted,
                "verification_status": verification.status,
                "verification_reasons": list(verification.reasons),
                "checked_residues": list(verification.checked_residues),
                "newly_covered": candidate_newly_covered,
                "novelty_status": novelty_status,
                "equivalence_witness": witness,
                "is_novelty_result": (
                    verification.accepted
                    and bool(candidate_newly_covered)
                    and novelty_status == NOVELTY_STATUS_NEW
                ),
            }
        )

    delta = coverage_delta(accepted_base, accepted_candidates, coverage_modulus)
    return {
        "version": 1,
        "source": "certificate_novelty_screen",
        "lift_bound": lift_bound,
        "coverage_modulus": coverage_modulus,
        "base_certificate_count": len(base_list),
        "accepted_base_certificate_count": len(accepted_base),
        "candidate_certificate_count": len(candidate_list),
        "accepted": (
            bool(candidate_reports)
            and all(report["accepted"] for report in candidate_reports)
        ),
        "accepted_certificate_count": len(accepted_candidates),
        "newly_covered": _int_list(delta["newly_covered"]),
        "novelty_status": _aggregate_novelty_status(candidate_reports),
        "equivalence_witness": _aggregate_witness(candidate_reports),
        "novelty_candidate_count": sum(
            bool(report["is_novelty_result"]) for report in candidate_reports
        ),
        "candidate_reports": candidate_reports,
        "coverage_delta": delta,
    }


def classify_certificate(
    accepted_base_certificates: Sequence[Certificate],
    candidate: Certificate,
    *,
    accepted: bool,
    newly_covered: Sequence[int],
    lift_bound: int,
) -> tuple[str, dict[str, object] | None]:
    """Classify one certificate against accepted base certificates."""
    _validate_positive_int(lift_bound, "lift_bound")
    if not accepted:
        return (
            NOVELTY_STATUS_UNKNOWN,
            {"reason": "candidate was not accepted by symbolic verification"},
        )

    try:
        candidate_terms = canonical_terms(candidate.terms)
    except (SympifyError, SyntaxError, TypeError) as exc:
        return (NOVELTY_STATUS_UNKNOWN, {"reason": f"canonicalization failed: {exc}"})

    for base in accepted_base_certificates:
        if canonical_terms(base.terms) != candidate_terms:
            continue
        relation = _family_relation(
            candidate.modulus,
            candidate.residues,
            base.modulus,
            base.residues,
        )
        if relation["relation"] == "equal":
            return (
                NOVELTY_STATUS_DUPLICATE,
                _witness("duplicate", base, relation),
            )
        if relation["relation"] == "subset":
            return (
                NOVELTY_STATUS_REFINEMENT,
                _witness("refinement", base, relation),
            )

    for base in accepted_base_certificates:
        for multiplier in range(2, lift_bound + 1):
            if canonical_lifted_terms(base.terms, multiplier) != candidate_terms:
                continue
            relation = _family_relation(
                candidate.modulus,
                candidate.residues,
                base.modulus * multiplier,
                tuple(multiplier * residue for residue in base.residues),
            )
            if relation["relation"] in {"equal", "subset"}:
                witness = _witness("bounded_lift", base, relation)
                witness["multiplier"] = multiplier
                return (NOVELTY_STATUS_BOUNDED_LIFT, witness)

    if not newly_covered:
        return (
            NOVELTY_STATUS_UNKNOWN,
            {"reason": "accepted candidate covers no new residues"},
        )

    return (NOVELTY_STATUS_NEW, None)


def canonical_terms(terms: Sequence[str]) -> tuple[str, ...]:
    """Canonicalize certificate terms up to permutation."""
    n_symbol = sp.Symbol("n", integer=True)
    return tuple(sorted(_canonical_expression(term, n_symbol) for term in terms))


def canonical_lifted_terms(terms: Sequence[str], multiplier: int) -> tuple[str, ...]:
    """Canonicalize terms lifted by n = multiplier*m."""
    _validate_positive_int(multiplier, "multiplier")
    n_symbol = sp.Symbol("n", integer=True)
    lifted: list[str] = []
    for term in terms:
        expr = sp.sympify(term, locals={"n": n_symbol}, evaluate=False)
        lifted_expr = sp.Integer(multiplier) * expr.subs(
            n_symbol,
            sp.Rational(1, multiplier) * n_symbol,
        )
        lifted.append(_canonical_expression(lifted_expr, n_symbol))
    return tuple(sorted(lifted))


def _canonical_expression(term: object, n_symbol: sp.Symbol) -> str:
    expr = (
        term
        if isinstance(term, sp.Expr)
        else sp.sympify(term, locals={"n": n_symbol}, evaluate=False)
    )
    normalized = sp.factor(sp.cancel(sp.together(sp.simplify(expr))))
    return sp.srepr(normalized)


def _accepted_certificates(certificates: Sequence[Certificate]) -> list[Certificate]:
    return [
        certificate
        for certificate in certificates
        if verify_certificate(certificate).accepted
    ]


def _newly_covered(
    base_certificates: Sequence[Certificate],
    candidate_certificates: Sequence[Certificate],
    coverage_modulus: int,
) -> list[int]:
    delta = coverage_delta(
        list(base_certificates),
        list(candidate_certificates),
        coverage_modulus,
    )
    return _int_list(delta["newly_covered"])


def _family_relation(
    candidate_modulus: int,
    candidate_residues: Sequence[int],
    base_modulus: int,
    base_residues: Sequence[int],
) -> dict[str, object]:
    common_modulus = lcm(candidate_modulus, base_modulus)
    candidate_set = _expanded_residue_set(
        candidate_modulus,
        candidate_residues,
        common_modulus,
    )
    base_set = _expanded_residue_set(base_modulus, base_residues, common_modulus)
    if candidate_set == base_set:
        relation = "equal"
    elif candidate_set < base_set:
        relation = "subset"
    else:
        relation = "unrelated"
    return {
        "relation": relation,
        "common_modulus": common_modulus,
        "candidate_residues_mod_common": sorted(candidate_set),
        "base_residues_mod_common": sorted(base_set),
    }


def _expanded_residue_set(
    modulus: int,
    residues: Sequence[int],
    target_modulus: int,
) -> set[int]:
    expanded: set[int] = set()
    for residue in residues:
        normalized = residue % modulus
        expanded.update(range(normalized, target_modulus, modulus))
    return expanded


def _witness(
    witness_type: str,
    base: Certificate,
    relation: dict[str, object],
) -> dict[str, object]:
    return {
        "type": witness_type,
        "base_certificate": base.name,
        "relation": relation["relation"],
        "common_modulus": relation["common_modulus"],
        "candidate_residues_mod_common": relation[
            "candidate_residues_mod_common"
        ],
        "base_residues_mod_common": relation["base_residues_mod_common"],
    }


def _aggregate_novelty_status(
    candidate_reports: Sequence[dict[str, object]],
) -> str:
    statuses = [str(report["novelty_status"]) for report in candidate_reports]
    if not statuses:
        return NOVELTY_STATUS_UNKNOWN
    for status in (
        NOVELTY_STATUS_NEW,
        NOVELTY_STATUS_BOUNDED_LIFT,
        NOVELTY_STATUS_REFINEMENT,
    ):
        if status in statuses:
            return status
    if all(status == NOVELTY_STATUS_DUPLICATE for status in statuses):
        return NOVELTY_STATUS_DUPLICATE
    return NOVELTY_STATUS_UNKNOWN


def _aggregate_witness(
    candidate_reports: Sequence[dict[str, object]],
) -> dict[str, object] | None:
    for report in candidate_reports:
        witness = report["equivalence_witness"]
        if isinstance(witness, dict):
            return witness
    return None


def _validate_positive_int(value: int, name: str) -> None:
    if type(value) is not int or value <= 0:
        msg = f"{name} must be a positive integer"
        raise ValueError(msg)


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        msg = "field must be a list"
        raise TypeError(msg)
    return [int(item) for item in value]
