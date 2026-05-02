"""Branch-aware polynomial mining over multi-solution banks."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations, product

import sympy as sp

from es.bank import SolutionBankRecord
from es.candidates import CandidateReport
from es.certs import Certificate, verify_certificate
from es.core import normalize_terms, verify_triple


DEFAULT_MAX_DEGREE = 2
DEFAULT_MAX_COEFF_HEIGHT = 10_000
DEFAULT_MIN_SAMPLES = 5
DEFAULT_MAX_ANCHOR_RECORDS = 6
DEFAULT_MAX_ANCHOR_SOLUTIONS_PER_RECORD = 100
DEFAULT_MAX_CANDIDATES = 100
MAX_REPORTED_SAMPLES = 20

N_SYMBOL = sp.Symbol("n")


def mine_branch_polynomial_candidates(
    records: list[SolutionBankRecord],
    *,
    modulus: int,
    residue: int,
    max_degree: int = DEFAULT_MAX_DEGREE,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    max_anchor_records: int = DEFAULT_MAX_ANCHOR_RECORDS,
    max_anchor_solutions_per_record: int = DEFAULT_MAX_ANCHOR_SOLUTIONS_PER_RECORD,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    max_coeff_height: int = DEFAULT_MAX_COEFF_HEIGHT,
) -> list[CandidateReport]:
    """Mine branch-aware polynomial certificate candidates from a solution bank."""
    _validate_modulus_and_residue(modulus, residue)
    _validate_positive_int(min_samples, "min_samples")
    _validate_positive_int(max_anchor_records, "max_anchor_records")
    _validate_positive_int(
        max_anchor_solutions_per_record,
        "max_anchor_solutions_per_record",
    )
    _validate_positive_int(max_candidates, "max_candidates")
    if type(max_degree) is not int or max_degree < 0:
        msg = "max_degree must be a nonnegative integer"
        raise ValueError(msg)
    if type(max_coeff_height) is not int or max_coeff_height <= 0:
        msg = "max_coeff_height must be a positive integer"
        raise ValueError(msg)

    selected = sorted(
        (
            record
            for record in records
            if record.checked and record.solutions and record.n % modulus == residue
        ),
        key=lambda record: record.n,
    )
    if not selected:
        return []

    sample_count = len(selected)
    samples = tuple(record.n for record in selected[:MAX_REPORTED_SAMPLES])
    min_n = selected[0].n
    if sample_count < min_samples:
        return [
            CandidateReport(
                name=f"branch_candidate_mod_{modulus}_residue_{residue}_deg_{max_degree}_0",
                modulus=modulus,
                residues=(residue,),
                min_n=min_n,
                terms=(),
                status="needs_review",
                verification_status="needs_review",
                verification_reasons=(
                    f"need at least {min_samples} checked samples; got {sample_count}",
                ),
                sample_count=sample_count,
                samples=samples,
                support_count=sample_count,
                diagnostics=(
                    f"need at least {min_samples} checked samples; got {sample_count}",
                ),
            )
        ]

    anchor_records = selected[:max_anchor_records]
    reports: list[CandidateReport] = []
    seen_terms: set[tuple[str, str, str]] = set()
    report_index = 0

    for degree in range(max_degree, -1, -1):
        anchor_size = degree + 1
        if len(anchor_records) < anchor_size:
            continue

        for chosen_records in combinations(anchor_records, anchor_size):
            formula_groups = [
                _candidate_formulas_for_position(
                    chosen_records,
                    selected,
                    position=position,
                    degree=degree,
                    max_anchor_solutions_per_record=max_anchor_solutions_per_record,
                    max_coeff_height=max_coeff_height,
                )
                for position in range(3)
            ]
            if any(not formulas for formulas in formula_groups):
                continue

            for formulas in product(*formula_groups):
                term_strings = tuple(_format_expr(formula) for formula in formulas)
                if term_strings in seen_terms:
                    continue
                seen_terms.add(term_strings)

                diagnostics = _validate_branch_on_records(formulas, selected)
                if diagnostics:
                    continue

                name = (
                    f"branch_candidate_mod_{modulus}_residue_{residue}_deg_"
                    f"{degree}_{report_index}"
                )
                verification = verify_certificate(
                    Certificate(
                        name=name,
                        modulus=modulus,
                        residues=(residue,),
                        min_n=min_n,
                        terms=term_strings,
                        description="Mined branch-aware polynomial candidate.",
                    )
                )
                if verification.accepted:
                    reports.append(
                        CandidateReport(
                            name=name,
                            modulus=modulus,
                            residues=(residue,),
                            min_n=min_n,
                            terms=term_strings,
                            status="accepted",
                            verification_status="accepted",
                            verification_reasons=(
                                "passed symbolic certificate verification",
                            ),
                            sample_count=sample_count,
                            samples=samples,
                            support_count=sample_count,
                        )
                    )
                    return reports

                verification_diagnostics = tuple(
                    f"failed symbolic certificate verification: {reason}"
                    for reason in verification.reasons
                )
                reports.append(
                    CandidateReport(
                        name=name,
                        modulus=modulus,
                        residues=(residue,),
                        min_n=min_n,
                        terms=term_strings,
                        status="rejected",
                        verification_status=verification.status,
                        verification_reasons=verification.reasons,
                        sample_count=sample_count,
                        samples=samples,
                        support_count=sample_count,
                        diagnostics=verification_diagnostics,
                    )
                )
                report_index += 1
                if len(reports) >= max_candidates:
                    return reports

    return reports


def _candidate_formulas_for_position(
    anchor_records: Sequence[SolutionBankRecord],
    sample_records: Sequence[SolutionBankRecord],
    *,
    position: int,
    degree: int,
    max_anchor_solutions_per_record: int,
    max_coeff_height: int,
) -> tuple[sp.Expr, ...]:
    value_groups = [
        tuple(
            sorted(
                {
                    solution[position]
                    for solution in record.solutions[:max_anchor_solutions_per_record]
                }
            )
        )
        for record in anchor_records
    ]
    sample_value_sets = {
        record.n: {solution[position] for solution in record.solutions}
        for record in sample_records
    }
    formulas: list[sp.Expr] = []
    seen: set[str] = set()

    for values in product(*value_groups):
        points = [
            (record.n, value)
            for record, value in zip(anchor_records, values, strict=True)
        ]
        formula = _interpolate_formula_exact(
            points,
            degree=degree,
            max_coeff_height=max_coeff_height,
        )
        if formula is None:
            continue

        key = _format_expr(formula)
        if key in seen:
            continue
        if not _formula_matches_position_values(formula, sample_records, sample_value_sets):
            continue

        seen.add(key)
        formulas.append(formula)

    return tuple(formulas)


def _formula_matches_position_values(
    formula: sp.Expr,
    records: Sequence[SolutionBankRecord],
    values_by_n: dict[int, set[int]],
) -> bool:
    for record in records:
        value = _evaluate_integer_expr(formula, record.n)
        if value is None or value not in values_by_n[record.n]:
            return False
    return True


def _interpolate_formula_exact(
    points: list[tuple[int, int]],
    *,
    degree: int,
    max_coeff_height: int,
) -> sp.Expr | None:
    unique_points = _unique_integer_points(points)
    if len(unique_points) != degree + 1:
        return None

    interpolation_points = [
        (sp.Integer(x_value), sp.Integer(y_value)) for x_value, y_value in unique_points
    ]
    expr = sp.expand(sp.interpolate(interpolation_points, N_SYMBOL))

    try:
        polynomial = sp.Poly(expr, N_SYMBOL, domain=sp.QQ)
    except sp.polys.polyerrors.PolynomialError:
        return None

    if polynomial.degree() > degree:
        return None
    if any(
        _coefficient_height(coefficient) > max_coeff_height
        for coefficient in polynomial.all_coeffs()
    ):
        return None

    for x_value, y_value in unique_points:
        if sp.simplify(expr.subs(N_SYMBOL, x_value) - y_value) != 0:
            return None

    return sp.expand(polynomial.as_expr())


def _validate_branch_on_records(
    formulas: Sequence[sp.Expr],
    records: Sequence[SolutionBankRecord],
) -> tuple[str, ...]:
    diagnostics: list[str] = []

    for record in records:
        values: list[int] = []
        for formula in formulas:
            value = _evaluate_integer_expr(formula, record.n)
            if value is None:
                diagnostics.append(f"n={record.n}: formula did not evaluate to an integer")
                return tuple(diagnostics)
            values.append(value)

        try:
            terms = normalize_terms(values)
        except ValueError as exc:
            diagnostics.append(f"n={record.n}: invalid evaluated terms: {exc}")
            return tuple(diagnostics)

        if terms not in record.solutions:
            diagnostics.append(f"n={record.n}: evaluated triple is absent from solution bank")
            return tuple(diagnostics)
        if not verify_triple(record.n, terms):
            diagnostics.append(f"n={record.n}: evaluated triple failed exact verification")
            return tuple(diagnostics)

    return ()


def _evaluate_integer_expr(expr: sp.Expr, n_value: int) -> int | None:
    value = sp.cancel(expr.subs(N_SYMBOL, sp.Integer(n_value)))
    if not value.is_Rational:
        return None

    rational = sp.Rational(value)
    if rational.q != 1:
        return None

    return int(rational.p)


def _unique_integer_points(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    values_by_x: dict[int, int] = {}
    for x_value, y_value in points:
        if type(x_value) is not int or type(y_value) is not int:
            msg = "points must contain integer coordinates"
            raise ValueError(msg)
        existing = values_by_x.get(x_value)
        if existing is not None and existing != y_value:
            return []
        values_by_x[x_value] = y_value
    return sorted(values_by_x.items())


def _coefficient_height(coefficient: sp.Rational) -> int:
    rational = sp.Rational(coefficient)
    return max(abs(int(rational.p)), int(rational.q))


def _format_expr(expr: sp.Expr) -> str:
    return sp.sstr(sp.factor(expr))


def _validate_modulus_and_residue(modulus: int, residue: int | None) -> None:
    if type(modulus) is not int or modulus <= 0:
        msg = "modulus must be a positive integer"
        raise ValueError(msg)
    if type(residue) is not int or residue < 0 or residue >= modulus:
        msg = "residue must satisfy 0 <= residue < modulus"
        raise ValueError(msg)


def _validate_positive_int(value: int, field_name: str) -> None:
    if type(value) is not int or value <= 0:
        msg = f"{field_name} must be a positive integer"
        raise ValueError(msg)
